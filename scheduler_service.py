"""Local scheduler for CRM sync, market intelligence, and email monitoring."""

from __future__ import annotations

import argparse
import io
import json
import logging
import os
import time
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from apscheduler.executors.pool import ThreadPoolExecutor
from apscheduler.schedulers.background import BackgroundScheduler

ROOT = Path(__file__).resolve().parent
LOG_DIR = ROOT / "logs"
LOG_DIR.mkdir(exist_ok=True)
STOP_FLAG = LOG_DIR / "stop.flag"
LOG_FILE = LOG_DIR / "scheduler.log"
EMAIL_MONITOR_STATE = LOG_DIR / "email_monitor_state.json"
BOT_NOTIFICATION_QUEUE = LOG_DIR / "wecom_bot_notifications.jsonl"


class UTF8FileHandler(logging.Handler):
    """Open per write so log rotation also works on Windows."""

    def emit(self, record):
        try:
            with open(LOG_FILE, "a", encoding="utf-8-sig") as log_file:
                log_file.write(self.format(record) + "\n")
        except Exception:
            self.handleError(record)


logger = logging.getLogger("scheduler")
logger.setLevel(logging.INFO)
logger.handlers.clear()
logger.propagate = False
handler = UTF8FileHandler()
handler.setFormatter(
    logging.Formatter(
        "%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
)
logger.addHandler(handler)


class UnicodeLoggerWriter(io.TextIOBase):
    """Send output from command-style jobs into the scheduler log."""

    def write(self, message):
        if not message:
            return 0
        text = str(message).strip()
        if text:
            logger.info(text)
        return len(message)

    def flush(self):
        pass


def clean_old_logs():
    """Keep two days of archives and rotate the active log at 10 MB."""
    expire = datetime.now() - timedelta(days=2)
    for file in LOG_DIR.glob("scheduler.log.*"):
        try:
            if datetime.fromtimestamp(file.stat().st_mtime) < expire:
                file.unlink()
        except OSError:
            logger.warning("无法清理历史日志：%s", file)
    try:
        if LOG_FILE.exists() and LOG_FILE.stat().st_size > 10 * 1024 * 1024:
            backup = LOG_DIR / f"scheduler.log.{datetime.now():%Y%m%d_%H%M%S}"
            LOG_FILE.rename(backup)
    except OSError:
        logger.exception("Scheduler 日志轮转失败。")


def sync_job():
    clean_old_logs()
    logger.info("开始执行 CRM 同步任务...")
    writer = UnicodeLoggerWriter()
    try:
        with redirect_stdout(writer), redirect_stderr(writer):
            from run_sync import main

            main()
        logger.info("CRM 同步任务完成。")
    except Exception:
        logger.exception("CRM 同步任务异常。")


def _database_snapshot():
    """Return read-only counters used to audit one intelligence run."""
    from app.db import get_connection

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM lead_signals")
            signals = cur.fetchone()[0]
            cur.execute("SELECT COUNT(*) FROM intelligence_runs")
            runs = cur.fetchone()[0]
    return {"lead_signals": signals, "intelligence_runs": runs}


def intelligence_job():
    """Collect ClinicalTrials.gov and openFDA data for monitored products."""
    clean_old_logs()
    started_at = datetime.now().astimezone()
    logger.info("开始自动采集市场情报，批次时间：%s。", started_at.isoformat())
    writer = UnicodeLoggerWriter()
    before = None
    try:
        before = _database_snapshot()
    except Exception:
        logger.exception("采集前数据库计数失败；采集仍将继续。")
    try:
        with redirect_stdout(writer), redirect_stderr(writer):
            from scripts.run_daily_intelligence import main as run_intelligence

            summary = run_intelligence()
    except Exception:
        logger.exception("市场情报自动采集异常。")
        return
    after = None
    try:
        after = _database_snapshot()
    except Exception:
        logger.exception("采集后数据库计数失败；不影响已保存的数据。")
    elapsed = (datetime.now().astimezone() - started_at).total_seconds()
    logger.info("市场情报自动采集完成，耗时 %.1f 秒，结果：%s。", elapsed, summary)
    if before is not None and after is not None:
        logger.info(
            "数据库变化：lead_signals %+d（当前 %d），intelligence_runs %+d（当前 %d）。",
            after["lead_signals"] - before["lead_signals"],
            after["lead_signals"],
            after["intelligence_runs"] - before["intelligence_runs"],
            after["intelligence_runs"],
        )


def load_email_monitor_state():
    try:
        return json.loads(EMAIL_MONITOR_STATE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}


def save_email_monitor_state(summary):
    EMAIL_MONITOR_STATE.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def admin_userids():
    from app.db import get_connection

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT wecom_userid FROM agent_users
                WHERE role = 'admin' AND is_active IS TRUE
                ORDER BY wecom_userid
                """
            )
            return [row[0] for row in cur.fetchall()]


def queue_notification(message, recipients, kind='business'):
    recipients = list(dict.fromkeys(r for r in recipients if r))
    if not recipients:
        logger.warning("有通知待推送，但没有可接收的企微用户。")
        return
    item = {
        "kind": kind,
        "recipients": recipients,
        "message": message,
        "created_at": datetime.now().astimezone().isoformat(),
    }
    with open(BOT_NOTIFICATION_QUEUE, "a", encoding="utf-8") as queue:
        queue.write(json.dumps(item, ensure_ascii=False) + "\n")


def queue_bot_notification(message, kind='business'):
    recipients = admin_userids()
    if kind == 'technical_error':
        recipients = [userid for userid in recipients if userid == 'cxw']
    queue_notification(message, recipients, kind)


def email_reply_monitor_job():
    logger.info("开始执行企微邮箱回复监控...")
    previous = load_email_monitor_state()
    try:
        from scripts.monitor_wecom_email_replies import main as monitor_replies

        summary = monitor_replies()
        rate_changed = bool(previous) and previous.get("reply_rate") != summary.get(
            "reply_rate"
        )
        if (summary["sent_matches"] or summary["reply_matches"] or rate_changed
                or summary.get('auto_reply_matches') or summary.get('failure_matches')):
            ps_lines = "\n".join(
                f"  · {r['salesperson_userid']}：发送 {r['sent_without_known_bounce']}，回复 {r['replied']}"
                + (f"，回复率 {r['reply_rate']}%" if r['reply_rate'] is not None else "")
                for r in summary.get('per_salesperson') or []
            )
            queue_bot_notification(
                "企微邮箱监控更新\n"
                f"新发送匹配：{summary['sent_matches']}\n"
                f"新待复核回复：{summary['reply_matches']}\n"
                f"自动回复：{summary.get('auto_reply_matches', 0)}；投递通知：{summary.get('failure_matches', 0)}\n"
                f"人工确认回复率：{summary['replied']}/{summary.get('sent_without_known_bounce', summary['sent'])} "
                f"({summary['reply_rate']}%)；分母为已发送且无已知退信客户，不代表确认送达。"
                + ("\n按销售分组：\n" + ps_lines if ps_lines else "")
            )
        save_email_monitor_state(summary)
        failure_state = EMAIL_MONITOR_STATE.with_suffix('.failure.json')
        failure_state.unlink(missing_ok=True)
        logger.info("企微邮箱回复监控完成。")
    except Exception as exc:
        logger.exception("企微邮箱回复监控失败。")
        try:
            notify_monitor_failure(exc)
        except Exception:
            logger.exception("无法将邮箱监控失败通知加入企微队列。")


def notify_monitor_failure(exc):
    import hashlib
    failure_state = EMAIL_MONITOR_STATE.with_suffix('.failure.json')
    message = f"企微邮箱回复监控失败：{type(exc).__name__}: {exc}"
    fingerprint = hashlib.sha256(message.encode()).hexdigest()
    try:
        previous = json.loads(failure_state.read_text(encoding='utf-8'))
    except (FileNotFoundError, json.JSONDecodeError):
        previous = {}
    if previous.get('fingerprint') == fingerprint:
        return
    queue_bot_notification(message, kind='technical_error')
    temp = failure_state.with_suffix('.tmp')
    temp.write_text(json.dumps({'fingerprint': fingerprint}), encoding='utf-8')
    temp.replace(failure_state)


def mail_followup_job():
    logger.info("开始执行外联跟进计时...")
    try:
        from app.mail.followup import (
            refresh_followups, due_briefs, mark_briefed, sales_brief, admin_summary,
        )
        refresh_followups()
        briefs = due_briefs()
        admins = admin_userids()
        summary = admin_summary(briefs)
        if summary:
            queue_notification(summary, admins)
        by_actor = {}
        for row in briefs:
            by_actor.setdefault(row['actor_userid'], []).append(row)
        for actor, rows in by_actor.items():
            queue_notification('\n\n'.join(sales_brief(r) for r in rows), [actor])
        for row in briefs:
            mark_briefed(row['actor_userid'], row['mailbox'], row['recipient_email'])
        logger.info("外联跟进计时完成，到期 %d 位。", len(briefs))
    except Exception:
        logger.exception("外联跟进计时任务异常。")


def mail_workbench_job():
    """One five-minute pass over the same scheduler: sync, link, project.

    Disabled by default. It never sends mail and never creates CRM objects.
    """
    if os.getenv("UTIDE_MAIL_WORKBENCH_SYNC_ENABLED") != "1":
        return
    users = [value.strip() for value in (os.getenv("UTIDE_MAIL_CRM_USERS") or "").split(",") if value.strip()]
    if not users:
        logger.warning("邮件跟进同步已启用，但未配置 UTIDE_MAIL_CRM_USERS；本轮跳过。")
        return
    from app.access_control import load_principal
    from app.mail.accounts import authorize_mail
    from app.mail.crm_projection import sync_mail_crm
    from app.mail.prospects import ProspectService
    from app.mail.sync import sync_user
    for actor in users:
        try:
            logger.info("邮件跟进同步：开始同步 %s 的本人邮箱。", actor)
            sync_user(actor)
        except Exception as exc:
            logger.warning("邮件跟进同步：%s 邮箱同步失败（%s），保留断点；本轮继续其他账号。",
                           actor, type(exc).__name__)
        try:
            principal = load_principal(actor)
            mailbox = authorize_mail(actor, "read", principal)
            counts = ProspectService().link_sent_mail(actor, mailbox)
            logger.info("邮件跟进同步：%s 的待触达关联结果 %s。", actor, counts)
        except Exception:
            logger.exception("邮件跟进同步：%s 的待触达关联失败。", actor)
        try:
            logger.info("邮件跟进同步：%s 的邮件工作台写入结果 %s。", actor, sync_mail_crm(actor))
        except Exception:
            logger.exception("邮件跟进同步：%s 的邮件工作台写入失败。", actor)
        try:
            logger.info("邮件跟进同步：%s 的待触达工作台写入结果 %s。",
                        actor, ProspectService().sync_projection(actor))
        except Exception:
            logger.exception("邮件跟进同步：%s 的待触达工作台写入失败。", actor)


def _intelligence_hours():
    raw_hours = os.getenv("MARKET_INTELLIGENCE_HOURS", "9")
    try:
        hours = sorted({int(value.strip()) for value in raw_hours.split(",")})
    except ValueError as exc:
        raise ValueError("MARKET_INTELLIGENCE_HOURS 必须是逗号分隔的小时") from exc
    if not hours or any(hour < 0 or hour > 23 for hour in hours):
        raise ValueError("MARKET_INTELLIGENCE_HOURS 必须在 0 到 23 之间")
    return hours


def build_scheduler(mode="all"):
    if mode not in ("all", "intelligence"):
        raise ValueError("Unknown scheduler mode")
    timezone_name = os.getenv("SCHEDULER_TIMEZONE", "Asia/Shanghai")
    timezone = ZoneInfo(timezone_name)
    # These jobs redirect process-wide stdout and share the same database. A single
    # worker prevents their output and transactions from overlapping.
    scheduler = BackgroundScheduler(
        timezone=timezone,
        executors={"default": ThreadPoolExecutor(max_workers=1)},
    )
    sync_seconds = 0
    if mode == "all":
        sync_seconds = max(10, int(os.getenv("CRM_SYNC_INTERVAL_SECONDS", "300")))
        scheduler.add_job(
            sync_job,
            "interval",
            seconds=sync_seconds,
            id="sync_job",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
    hours = _intelligence_hours()
    scheduler.add_job(
        intelligence_job,
        "cron",
        hour=",".join(str(hour) for hour in hours),
        minute=0,
        id="intelligence_job",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=30 * 60,
    )
    monitor_minutes = 0
    if mode == "all":
        monitor_minutes = max(
            5, int(os.getenv("WECOM_EMAIL_MONITOR_INTERVAL_MINUTES", "5"))
        )
        scheduler.add_job(
            email_reply_monitor_job,
            "interval",
            minutes=monitor_minutes,
            id="email_reply_monitor_job",
            replace_existing=True,
            next_run_time=datetime.now(timezone) + timedelta(seconds=10),
            max_instances=1,
            coalesce=True,
        )
    followup_minutes = 0
    if mode == "all":
        followup_minutes = max(
            30, int(os.getenv("WECOM_MAIL_FOLLOWUP_INTERVAL_MINUTES", "360"))
        )
        scheduler.add_job(
            mail_followup_job,
            "interval",
            minutes=followup_minutes,
            id="mail_followup_job",
            replace_existing=True,
            next_run_time=datetime.now(timezone) + timedelta(seconds=20),
            max_instances=1,
            coalesce=True,
        )
    workbench_minutes = 0
    if mode == "all":
        workbench_minutes = max(
            5, int(os.getenv("UTIDE_MAIL_WORKBENCH_INTERVAL_MINUTES", "5"))
        )
        scheduler.add_job(
            mail_workbench_job,
            "interval",
            minutes=workbench_minutes,
            id="mail_workbench_job",
            replace_existing=True,
            next_run_time=datetime.now(timezone) + timedelta(seconds=40),
            max_instances=1,
            coalesce=True,
        )
    return (scheduler, sync_seconds, hours, monitor_minutes, followup_minutes,
            workbench_minutes, timezone_name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("all", "intelligence"), default="all")
    args = parser.parse_args()
    clean_old_logs()
    scheduler, sync_seconds, hours, monitor_minutes, followup_minutes, workbench_minutes, timezone_name = build_scheduler(args.mode)
    scheduler.start()
    if args.mode == "intelligence":
        logger.info("市场情报独立调度启动：每天 %s；时区 %s。",
                    ",".join(f"{hour:02d}:00" for hour in hours), timezone_name)
    else:
        logger.info(
            "Scheduler 启动：CRM sync 每 %d 秒；市场情报每天 %s；"
            "邮箱监控每 %d 分钟；外联跟进每 %d 分钟；邮件跟进同步每 %d 分钟；时区 %s。",
            sync_seconds,
            ",".join(f"{hour:02d}:00" for hour in hours),
            monitor_minutes,
            followup_minutes,
            workbench_minutes,
            timezone_name,
        )
    try:
        while not STOP_FLAG.exists():
            time.sleep(1)
        logger.info("收到停止信号。")
    finally:
        scheduler.shutdown(wait=True)
        logger.info("Scheduler 已停止。")


if __name__ == "__main__":
    main()
