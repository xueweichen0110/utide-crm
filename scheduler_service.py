# """
# V7.2 Scheduler Service
# Only scheduler_service.py changes:
# - UTF-8 Chinese logs
# - Windows safe log handling
# - retry limit for log rotation errors
# - capture sync output
# - cleanup old logs
# """
#
# from pathlib import Path
# import time
# import logging
# import io
# from datetime import datetime, timedelta
# from contextlib import redirect_stdout, redirect_stderr
# from apscheduler.schedulers.background import BackgroundScheduler
#
# ROOT = Path(__file__).resolve().parent
# LOG_DIR = ROOT / "logs"
# LOG_DIR.mkdir(exist_ok=True)
#
# STOP_FLAG = LOG_DIR / "stop.flag"
# LOG_FILE = LOG_DIR / "scheduler.log"
#
# MAX_ROTATE_RETRY = 3
# rotate_error_count = 0
#
#
# class UTF8FileLogger(logging.Handler):
#     def emit(self, record):
#         try:
#             with open(LOG_FILE, "a", encoding="utf-8-sig") as f:
#                 f.write(self.format(record) + "\n")
#         except Exception:
#             pass
#
#
# logger = logging.getLogger("scheduler")
# logger.setLevel(logging.INFO)
# logger.handlers.clear()
# logger.propagate = False
#
# handler = UTF8FileLogger()
# handler.setFormatter(
#     logging.Formatter(
#         "%(asctime)s [%(levelname)s] %(message)s",
#         datefmt="%Y-%m-%d %H:%M:%S"
#     )
# )
# logger.addHandler(handler)
#
#
# def clean_old_logs():
#     expire = datetime.now() - timedelta(minutes=60)
#
#     for file in LOG_DIR.glob("scheduler.log.*"):
#         try:
#             if datetime.fromtimestamp(file.stat().st_mtime) < expire:
#                 file.unlink()
#         except Exception:
#             pass
#
#
# class LogWriter(io.StringIO):
#     def write(self, message):
#         message = message.strip()
#         if message:
#             logger.info(message)
#         return len(message)
#
#     def flush(self):
#         pass
#
#
# def sync_job():
#     clean_old_logs()
#
#     logger.info("开始执行同步任务...")
#
#     writer = LogWriter()
#
#     try:
#         with redirect_stdout(writer), redirect_stderr(writer):
#             from run_sync import main
#             main()
#
#         logger.info("同步任务完成。")
#
#     except Exception:
#         logger.exception("同步任务异常。")
#
#
# def main():
#     clean_old_logs()
#
#     scheduler = BackgroundScheduler()
#
#     scheduler.add_job(
#         sync_job,
#         "interval",
#         seconds=60,
#         id="sync_job",
#         replace_existing=True
#     )
#
#     scheduler.start()
#
#     logger.info("Scheduler启动，每60秒执行一次同步任务。")
#
#     try:
#         while True:
#             if STOP_FLAG.exists():
#                 logger.info("收到停止信号。")
#                 break
#             time.sleep(1)
#
#     finally:
#         scheduler.shutdown(wait=True)
#         logger.info("Scheduler已停止。")
#
#
# if __name__ == "__main__":
#     main()








"""
V7.3 Scheduler Service

仅修改 scheduler_service.py

修复：
1. 中文日志乱码
2. run_sync 输出乱码
3. Windows GBK/UTF-8兼容
4. 保留V7停止逻辑
5. 保留60秒同步逻辑
"""

from pathlib import Path
import time
import logging
import io
import sys
import json
import os
from datetime import datetime, timedelta
from contextlib import redirect_stdout, redirect_stderr

from apscheduler.schedulers.background import BackgroundScheduler


ROOT = Path(__file__).resolve().parent
LOG_DIR = ROOT / "logs"
LOG_DIR.mkdir(exist_ok=True)

STOP_FLAG = LOG_DIR / "stop.flag"
LOG_FILE = LOG_DIR / "scheduler.log"
EMAIL_MONITOR_STATE = LOG_DIR / "email_monitor_state.json"
BOT_NOTIFICATION_QUEUE = LOG_DIR / "wecom_bot_notifications.jsonl"


class UTF8FileHandler(logging.Handler):
    """
    Windows安全日志写入
    避免TimedRotatingFileHandler文件锁问题
    """

    def emit(self, record):
        try:
            with open(
                LOG_FILE,
                "a",
                encoding="utf-8-sig"
            ) as f:
                f.write(self.format(record) + "\n")
        except Exception:
            pass


logger = logging.getLogger("scheduler")
logger.setLevel(logging.INFO)
logger.handlers.clear()
logger.propagate = False

handler = UTF8FileHandler()
handler.setFormatter(
    logging.Formatter(
        "%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )
)

logger.addHandler(handler)


def clean_old_logs():
    """
    删除超过60分钟历史日志
    """
    expire = datetime.now() - timedelta(minutes=60)

    for file in LOG_DIR.glob("scheduler.log.*"):
        try:
            if datetime.fromtimestamp(file.stat().st_mtime) < expire:
                file.unlink()
        except Exception:
            pass


class UnicodeLoggerWriter(io.TextIOBase):
    """
    捕获同步任务print输出

    自动处理：
    UTF-8
    GBK
    Windows中文编码
    """

    def write(self, message):

        if not message:
            return 0

        try:
            text = str(message)

            if text.strip():
                logger.info(
                    text.strip()
                )

        except Exception:

            try:
                text = message.encode(
                    "gbk",
                    errors="ignore"
                ).decode(
                    "utf-8",
                    errors="ignore"
                )

                if text.strip():
                    logger.info(text.strip())

            except Exception:
                pass

        return len(message)


    def flush(self):
        pass


def sync_job():

    clean_old_logs()

    logger.info(
        "开始执行同步任务..."
    )

    writer = UnicodeLoggerWriter()

    try:

        with redirect_stdout(writer), redirect_stderr(writer):

            from run_sync import main

            main()


        logger.info(
            "同步任务完成。"
        )

    except Exception:

        logger.exception(
            "同步任务异常。"
        )


def load_email_monitor_state():
    try:
        return json.loads(EMAIL_MONITOR_STATE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}


def save_email_monitor_state(summary):
    EMAIL_MONITOR_STATE.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def admin_userids():
    from app.db import get_connection

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT wecom_userid
                FROM agent_users
                WHERE role = 'admin' AND is_active IS TRUE
                ORDER BY wecom_userid
                """
            )
            return [row[0] for row in cur.fetchall()]


def queue_bot_notification(message):
    recipients = admin_userids()
    if not recipients:
        logger.warning("邮箱监控有变化，但没有启用的企微管理员可接收通知。")
        return
    item = {
        "recipients": recipients,
        "message": message,
        "created_at": datetime.now().astimezone().isoformat(),
    }
    with open(BOT_NOTIFICATION_QUEUE, "a", encoding="utf-8") as queue:
        queue.write(json.dumps(item, ensure_ascii=False) + "\n")


def email_reply_monitor_job():
    logger.info("开始执行企微邮箱回复监控...")
    previous = load_email_monitor_state()
    try:
        from scripts.monitor_wecom_email_replies import main as monitor_replies

        summary = monitor_replies()
        rate_changed = (
            bool(previous)
            and previous.get("reply_rate") != summary.get("reply_rate")
        )
        if summary["sent_matches"] or summary["reply_matches"] or rate_changed:
            queue_bot_notification(
                "企微邮箱监控更新\n"
                f"新发送匹配：{summary['sent_matches']}\n"
                f"新回复：{summary['reply_matches']}\n"
                f"当前回复率：{summary['replied']}/{summary['sent']} "
                f"({summary['reply_rate']}%)"
            )
        save_email_monitor_state(summary)
        logger.info("企微邮箱回复监控完成。")
    except Exception as exc:
        logger.exception("企微邮箱回复监控失败。")
        try:
            queue_bot_notification(f"企微邮箱回复监控失败：{type(exc).__name__}: {exc}")
        except Exception:
            logger.exception("无法将邮箱监控失败通知加入企微队列。")


def main():

    clean_old_logs()

    scheduler = BackgroundScheduler()

    scheduler.add_job(
        sync_job,
        "interval",
        seconds=60,
        id="sync_job",
        replace_existing=True
    )

    monitor_minutes = max(
        5,
        int(os.getenv("WECOM_EMAIL_MONITOR_INTERVAL_MINUTES", "60")),
    )
    scheduler.add_job(
        email_reply_monitor_job,
        "interval",
        minutes=monitor_minutes,
        id="email_reply_monitor_job",
        replace_existing=True,
        next_run_time=datetime.now() + timedelta(seconds=10),
        max_instances=1,
        coalesce=True,
    )

    scheduler.start()

    logger.info(
        "Scheduler启动，每60秒执行一次同步任务。"
    )
    logger.info(
        f"企微邮箱回复监控已启用，每{monitor_minutes}分钟执行一次。"
    )


    try:

        while True:

            if STOP_FLAG.exists():

                logger.info(
                    "收到停止信号。"
                )

                break

            time.sleep(1)

    finally:

        scheduler.shutdown(
            wait=True
        )

        logger.info(
            "Scheduler已停止。"
        )


if __name__ == "__main__":
    main()
