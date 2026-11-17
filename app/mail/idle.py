"""IMAP IDLE is a wake-up signal; sync_user remains the only ingestion path."""
from contextlib import contextmanager
import json
import ssl
import threading
import time

from app.mail.accounts import account_configs, authorize_mail, mail_environment
from app.mail.pilot import pilot_users
from app.mail.sync import sync_user

RENEW_SECONDS = 9 * 60
FALLBACK_SECONDS = 15 * 60
RETRY_SECONDS = 30


def report(event, actor, **fields):
    # Call sites pass only fixed status/count fields, never server text or credentials.
    print(json.dumps({'event': event, 'actor': actor, **fields}, ensure_ascii=False), flush=True)


@contextmanager
def open_idle(actor):
    if actor not in pilot_users():
        raise ValueError('不是试验账号')
    address = authorize_mail(actor, 'read')
    env = mail_environment(actor)
    if env['WECOM_MAIL_USERNAME'] != address:
        raise ValueError('邮箱绑定已改变')
    from imapclient import IMAPClient
    with IMAPClient('imap.exmail.qq.com', port=993, ssl=True,
                    ssl_context=ssl.create_default_context(), timeout=20) as box:
        box.login(address, env['WECOM_MAIL_APP_PASSWORD'])
        if not box.has_capability('IDLE'):
            raise ValueError('邮箱服务器不支持 IDLE')
        yield box


def notify(responses, pending):
    """Ignore flag changes; bodies and raw server responses never enter logs."""
    for row in responses:
        if row and row[0] == b'BYE':
            raise ConnectionError('邮箱已断开')
        if len(row) > 1 and row[1] in (b'EXISTS', b'RECENT'):
            pending.set()


def listen(actor, folder, pending, stop):
    while not stop.is_set():
        try:
            with open_idle(actor) as box:
                box.select_folder(folder, readonly=True)
                first = True
                while not stop.is_set():
                    # Recheck revocation at each renewal; sync_user rechecks before writing.
                    authorize_mail(actor, 'read')
                    box.idle()
                    try:
                        if first:
                            pending.set()  # Catch up after startup/reconnect, including subscribe races.
                            report('listening', actor, folder=folder)
                            first = False
                        until = time.monotonic() + RENEW_SECONDS
                        while not stop.is_set() and time.monotonic() < until:
                            responses = box.idle_check(timeout=min(15, max(0, until - time.monotonic())))
                            notify(responses, pending)
                            if not responses:
                                # Some socket EOFs surface as an empty response in IMAPClient.
                                # Avoid a hot loop until renewal detects the broken connection.
                                stop.wait(1)
                    finally:
                        _, responses = box.idle_done()
                        notify(responses, pending)
        except Exception as error:
            report('reconnecting', actor, folder=folder, error_type=type(error).__name__)
            stop.wait(RETRY_SECONDS)


def sync_pending(actor, pending, stop):
    while not stop.is_set():
        # This waits for local notifications, not a query to the mail server.
        pending.wait(FALLBACK_SECONDS)
        if stop.is_set():
            return
        pending.clear()  # New notifications during sync remain set for the next pass.
        try:
            result = sync_user(actor)
            status = result['status']
            processed = result.get('processed', 0)
            details={key:result[key] for key in ('error_type','sqlstate','constraint') if result.get(key)}
            report('sync', actor, status=status, processed=processed,**details)
            if status=='ok':
                try:
                    from app.mail.sales_intake import sync_sales_mail
                    intake=sync_sales_mail(actor)
                    if intake.get('counts'):report('sales_mail_intake',actor,counts=intake['counts'])
                    if intake.get('has_more') and any(intake.get('counts',{}).get(state) for state in ('linked','excluded','needs_review')):
                        pending.set()
                except Exception as error:report('sales_mail_intake_error',actor,error_type=type(error).__name__)
                try:
                    from app.mail.cleanup import CleanupRepository
                    count=CleanupRepository().expire(actor,authorize_mail(actor,'read'))
                    if count:report('pending_expired',actor,count=count)
                except Exception as error:report('pending_cleanup_error',actor,error_type=type(error).__name__)
                try:
                    from app.mail.crm_projection import sync_mail_crm
                    projected=sync_mail_crm(actor)
                    if projected.get('counts'):report('crm_mail_sync',actor,counts=projected['counts'])
                except Exception as error:report('crm_mail_sync_error',actor,error_type=type(error).__name__)
            if status != 'ok':
                pending.set()
                stop.wait(RETRY_SECONDS)
            elif processed >= 100:
                # Each folder fetches at most 100 rows; drain possible backlog without
                # waiting for another EXISTS notification. One empty pass is harmless.
                pending.set()
        except Exception as error:
            report('sync_error', actor, error_type=type(error).__name__)
            pending.set()
            stop.wait(RETRY_SECONDS)


def run(users, stop):
    configs = account_configs()
    threads = []
    for actor in users:
        pending = threading.Event()
        pending.set()
        threads.append(threading.Thread(target=sync_pending, args=(actor, pending, stop), daemon=True))
        for folder in ('INBOX', configs[actor].get('sent_folder', 'Sent Messages')):
            threads.append(threading.Thread(target=listen, args=(actor, folder, pending, stop), daemon=True))
    for thread in threads:
        thread.start()
    try:
        while not stop.wait(1):
            if any(not thread.is_alive() for thread in threads):
                raise RuntimeError('邮箱监听线程已停止')
    finally:
        stop.set()
        deadline = time.monotonic() + 25
        for thread in threads:
            thread.join(timeout=max(0, deadline - time.monotonic()))

