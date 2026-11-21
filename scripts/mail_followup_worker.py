"""One worker for program-only mail reconciliation and projection."""
import argparse
import json
import os
import signal
import threading

from app.db import get_connection
from app.mail.followup_signal import wake_listener, wait_for_wakeup
from app.mail.workbench_sync import interval_seconds
from app.mail.webhook_sync import actors, authorized, run_once as project

OWNER_LOCK = 6182026111801


def project_leads(actor, lead_ids, *, apply=True, initial_ids=()):
    from app.screening.ai_lead_sync import run_one

    if not (os.getenv('UTIDE_LEADS_WEBHOOK_URL') and os.getenv('UTIDE_LEADS_SHEET_ID')):
        return {'state': 'not_configured', 'items': []}
    items = []
    for identifier in sorted(set(lead_ids)):
        try:
            result = run_one(actor, identifier, apply=apply, existing_only=identifier not in initial_ids)
            item = {'lead_id': identifier, 'state': result['state']}
            if not apply:
                item['plans'] = [row['todo'] for row in result.get('rows', [])]
            items.append(item)
        except Exception as error:
            items.append({'lead_id': identifier, 'state': 'blocked',
                          'error_type': type(error).__name__})
    failed = {'blocked', 'blocked_uncertain', 'completed_with_errors'}
    return {'state': 'completed_with_errors' if any(item['state'] in failed for item in items)
            else 'completed', 'items': items}


def run_once(apply=False, *, actor=None, ids=None, identity=False, live_identity=False):
    if identity and (not apply or not actor or len(ids or ()) != 1):
        raise ValueError("identity fallback requires one explicitly selected email")
    if live_identity and (not apply or not actor or not ids):
        raise ValueError('live identity requires scoped new mail')
    if os.getenv('UTIDE_MAIL_WEBHOOK_SYNC_ENABLED') != '1':
        return {'state': 'disabled'}
    scope = {'actor': actor, 'ids': ids} if actor else {}
    if not apply:
        projection = project(apply=False, **scope)
        if not ids or not actor:
            return projection
        mailbox = authorized(actor)
        with get_connection() as conn:
            conn.execute('SET TRANSACTION READ ONLY')
            lead_ids = [row[0] for row in conn.execute("""SELECT DISTINCT lead_id
                FROM customer_email_interactions WHERE actor_userid=%s AND mailbox=%s
                AND id=ANY(%s) AND lead_id IS NOT NULL""", (actor, mailbox, ids))]
        leads = project_leads(actor, lead_ids, apply=False)
        return {**projection, 'lead_projection': leads}
    results = []
    with get_connection() as conn:
        conn.autocommit = True
        if not conn.execute('SELECT pg_try_advisory_lock(%s)', (OWNER_LOCK,)).fetchone()[0]:
            return {'state': 'busy'}
        try:
            from app.mail.lead_mail_state import reconcile
            for current_actor, mailbox in actors():
                if actor and current_actor != actor:
                    continue
                try:
                    if authorized(current_actor) != mailbox:
                        raise ValueError('mailbox_changed')
                    screening = {'state': 'program_rules'}
                    linked = reconcile(current_actor, mailbox, ids=ids)
                    initial_ids = set()
                    if ids and actor == current_actor and os.getenv('UTIDE_MAIL_PUBLIC_CONTACT_INTAKE_ACTOR') == current_actor:
                        from app.mappings.ai_leads import target
                        from app.mail.public_contact_intake import reconcile_public_contacts
                        target()
                        initial_ids = set(reconcile_public_contacts(current_actor, mailbox, ids))
                    if live_identity or (identity and not initial_ids):
                        from app.mappings.ai_leads import target
                        from app.mail.identity_intake import reconcile_identity
                        target()
                        if live_identity:
                            initial_ids.update(reconcile_identity(current_actor, mailbox, ids, model_budget=1))
                        else:
                            initial_ids.update(reconcile_identity(current_actor, mailbox, ids))
                        if identity and not initial_ids and not linked.get('lead_ids'):
                            return {'state': 'pending_review', 'mail_id': ids[0]}
                    if initial_ids:
                        leads = project_leads(current_actor, set(linked.get('lead_ids', ())) | initial_ids,
                                              initial_ids=initial_ids)
                        if leads['state'] != 'completed' or any(
                                item['state'] != 'completed' for item in leads['items']
                            ):
                            return {'state': 'completed_with_errors', 'lead_projection': leads}
                    else:
                        leads = project_leads(current_actor, linked.get('lead_ids', []))
                    # Scheduled ingestion/projection never authorizes model-generated advice.
                    # A legacy env flag must not turn a user-triggered action into an automatic one.
                    analysis = {'state': 'manual_trigger_required'}
                    results.append({'actor': current_actor, 'screening': screening, 'links': linked,
                                    'lead_projection': leads, 'analysis': analysis})
                except Exception as error:
                    results.append({'actor': current_actor, 'state': 'failed', 'error_type': type(error).__name__})
            if not results and actor:
                return {'state': 'failed', 'error_type': 'actor_not_authorized'}
            if (identity or live_identity) and any(r.get('state') == 'failed' for r in results):
                return {'state': 'completed_with_errors', 'actors': results}
            projection = project(apply=True, **scope,
                                 **({'linked_update_only': True} if identity else {}))
            failed = (projection['state'] in ('failed', 'completed_with_errors')
                      or any(r.get('state') == 'failed'
                             or r.get('lead_projection', {}).get('state') == 'completed_with_errors'
                             for r in results))
            return {'state': 'completed_with_errors' if failed else 'completed',
                    'actors': results, 'projection': projection}
        finally:
            conn.execute('SELECT pg_advisory_unlock(%s)', (OWNER_LOCK,))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    modes = p.add_mutually_exclusive_group()
    modes.add_argument('--once', action='store_true')
    modes.add_argument('--loop', action='store_true')
    p.add_argument('--apply', action='store_true')
    p.add_argument('--actor')
    p.add_argument('--live-identity', action='store_true')
    p.add_argument('--identity-fallback', action='store_true')
    p.add_argument('--ids', help='Comma-separated mail interaction IDs for bounded acceptance')
    p.add_argument('--after-id', type=int, help='Pinned mailbox high-water mark for a scoped pilot')
    args = p.parse_args()
    if args.apply and not (args.once or args.loop):
        p.error('--apply requires --once or --loop')
    if args.loop and not args.apply:
        p.error('--loop requires --apply')
    ids = None
    if args.ids:
        try:
            ids = sorted({int(value) for value in args.ids.split(',')})
            if not ids or len(ids) > 20 or min(ids) < 1:
                raise ValueError()
        except ValueError:
            p.error('--ids requires 1..20 positive interaction IDs')
    if args.after_id is not None and (
            args.after_id < 0 or not args.loop or not args.actor or ids):
        p.error('--after-id requires --loop --apply --actor and no --ids')
    if args.after_id is None and (args.actor or ids) and (not args.actor or not ids or args.loop):
        p.error('bounded acceptance requires both --actor and --ids outside --loop')
    if args.once and args.apply and not ids:
        p.error('--once --apply requires explicit --actor and --ids')
    if args.identity_fallback and not (args.once and args.apply and args.actor and len(ids or ()) == 1):
        p.error('--identity-fallback requires --once --apply --actor and one --ids value')
    if args.live_identity and (not args.loop or args.after_id is None):
        p.error('--live-identity requires --loop --apply --actor and --after-id')
    delay = interval_seconds()
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    def tick():
        try:
            selected = ids
            if args.after_id is not None:
                selected = pilot_mail_ids(args.actor, args.after_id)
            result = (run_once(args.apply, actor=args.actor, ids=selected,
                                **({'identity': True} if args.identity_fallback else {}),
                                **({'live_identity': True} if args.live_identity else {}))
                      if selected != [] else {'state': 'waiting_for_new_mail'})
        except Exception as error:
            result = {'state': 'failed', 'error_type': type(error).__name__}
        print(json.dumps(result, ensure_ascii=False, default=str), flush=True)
        return int(result['state'] in ('failed', 'completed_with_errors')
                   or (args.identity_fallback and result['state'] != 'completed'))

    if not args.loop:
        return tick()
    while not stop.is_set():
        with wake_listener() as listener:
            tick()
            wait_for_wakeup(listener, stop, delay)
    return 0


def pilot_mail_ids(actor, after_id):
    mailbox = authorized(actor)
    with get_connection() as conn:
        return [row[0] for row in conn.execute(
            """SELECT id FROM customer_email_interactions
               WHERE actor_userid=%s AND mailbox=%s AND id>%s ORDER BY id""",
            (actor, mailbox, after_id))]


if __name__ == '__main__':
    raise SystemExit(main())
