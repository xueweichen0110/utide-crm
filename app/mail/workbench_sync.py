"""One authorized mail-workbench pass, shared by a scheduler or the dedicated CLI.

Does not send mail, ingest IMAP, or write CRM customer/contact/activity tables.
The existing mailbox listener remains the sole ingestion owner.
"""
import hashlib
import os

from fastapi import HTTPException

from app.access_control import load_principal
from app.db import get_connection
from app.mail.accounts import account_configs, authorize_mail


LOCK_KEY = int.from_bytes(hashlib.sha256(b'utide:mail-workbench-sync:v1').digest()[:8],
                          'big', signed=True)


def interval_seconds(environ=None):
    source = os.environ if environ is None else environ
    try:
        value = int(source.get('CRM_SYNC_INTERVAL_SECONDS', '300'))
    except (TypeError, ValueError):
        raise ValueError('CRM_SYNC_INTERVAL_SECONDS must be a positive integer') from None
    if value <= 0:
        raise ValueError('CRM_SYNC_INTERVAL_SECONDS must be a positive integer')
    return value


def require_sync_actor(actor):
    principal = load_principal(actor)
    principal.require('mail:crm-sync', 'write', actor)
    return principal, authorize_mail(actor, 'read', principal)


def active_actors():
    with get_connection() as conn:
        return [row[0] for row in conn.execute(
            'SELECT wecom_userid FROM agent_users WHERE is_active ORDER BY wecom_userid'
        ).fetchall()]


def eligible_actors():
    bound = account_configs()
    result = []
    for actor in active_actors():
        if actor not in bound:
            continue
        try:
            require_sync_actor(actor)
        except HTTPException as error:
            if error.status_code not in (401, 403):
                raise
            continue
        result.append(actor)
    return result


def prospect_service():
    from app.mail.prospects import ProspectService
    return ProspectService()


def sync_mail(actor):
    from app.mail.crm_projection import sync_mail_crm
    return sync_mail_crm(actor)


def run_once():
    if os.getenv('UTIDE_MAIL_WORKBENCH_SYNC_ENABLED') != '1':
        return {'state': 'disabled', 'actors': []}
    conn = get_connection()
    locked = False
    try:
        conn.autocommit = True
        locked = conn.execute('SELECT pg_try_advisory_lock(%s)', (LOCK_KEY,)).fetchone()[0]
        if not locked:
            return {'state': 'busy', 'actors': []}
        results = []
        for actor in eligible_actors():
            try:
                _, mailbox = require_sync_actor(actor)
                service = prospect_service()
                linked = service.link_sent_mail(actor, mailbox)
                # Recheck before each stage, in addition to projection's own checks.
                require_sync_actor(actor)
                mail = sync_mail(actor)
                require_sync_actor(actor)
                prospects = service.sync_projection(actor)
                results.append({'actor': actor, 'state': 'completed',
                                'linked': linked, 'mail': mail, 'prospects': prospects})
            except Exception as error:
                # No raw exception text: it may contain addresses or credentials.
                results.append({'actor': actor, 'state': 'failed',
                                'error_type': type(error).__name__})
        return {'state': 'completed_with_errors' if any(
            row['state'] == 'failed' for row in results) else 'completed', 'actors': results}
    finally:
        try:
            if locked:
                conn.execute('SELECT pg_advisory_unlock(%s)', (LOCK_KEY,))
        finally:
            conn.close()
