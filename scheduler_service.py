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
from datetime import datetime, timedelta
from contextlib import redirect_stdout, redirect_stderr

from apscheduler.schedulers.background import BackgroundScheduler


ROOT = Path(__file__).resolve().parent
LOG_DIR = ROOT / "logs"
LOG_DIR.mkdir(exist_ok=True)

STOP_FLAG = LOG_DIR / "stop.flag"
LOG_FILE = LOG_DIR / "scheduler.log"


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
    日志清理与轮转

    1. 删除超过2天的历史归档日志（scheduler.log.*）
    2. 主日志 scheduler.log 超过10MB时轮转归档
    """
    expire = datetime.now() - timedelta(days=2)

    for file in LOG_DIR.glob("scheduler.log.*"):
        try:
            if datetime.fromtimestamp(file.stat().st_mtime) < expire:
                file.unlink()
        except Exception:
            pass

    # 主日志超过10MB时归档，主文件下次写入自动重建
    max_size = 10 * 1024 * 1024
    try:
        if LOG_FILE.exists() and LOG_FILE.stat().st_size > max_size:
            backup = LOG_DIR / f"scheduler.log.{datetime.now():%Y%m%d_%H%M%S}"
            LOG_FILE.rename(backup)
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


def _log_intelligence_summary():
    """
    记录情报保存位置与本次入库统计
    """
    try:

        from app.db import (
            get_connection,
            DB_CONFIG,
        )

        conn = get_connection()

        try:

            with conn.cursor() as cur:

                cur.execute(
                    "SELECT COUNT(*) FROM lead_signals"
                )

                total = cur.fetchone()[0]

                cur.execute(
                    """
                    SELECT COUNT(*)
                    FROM lead_signals
                    WHERE created_at >= CURRENT_DATE
                    """
                )

                today = cur.fetchone()[0]

        finally:

            conn.close()

        logger.info(
            f"情报保存位置：PostgreSQL "
            f"{DB_CONFIG['host']}:{DB_CONFIG['port']}"
            f"/{DB_CONFIG['dbname']} "
            f"的 lead_signals 表。"
        )

        logger.info(
            f"当前情报总量：{total} 条，今日新增：{today} 条。"
        )

    except Exception:

        logger.warning(
            "统计情报入库数量失败，不影响采集结果。"
        )


def intelligence_job():
    """
    每天09:00与21:00执行情报采集任务
    调用 scripts/run_daily_intelligence.py
    遍历16个监控产品，采集
    ClinicalTrials.gov 与 openFDA 情报
    """

    logger.info(
        "开始收集情报..."
    )

    writer = UnicodeLoggerWriter()

    try:

        with redirect_stdout(writer), redirect_stderr(writer):

            from scripts.run_daily_intelligence import (
                main as run_intelligence,
            )

            run_intelligence()


        logger.info(
            "情报收集完成。"
        )

        _log_intelligence_summary()

    except Exception:

        logger.exception(
            "情报收集任务异常。"
        )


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

    scheduler.add_job(
        intelligence_job,
        "cron",
        hour="9,12,21",
        minute=0,
        id="intelligence_job",
        max_instances=1,
        replace_existing=True
    )

    scheduler.start()

    logger.info(
        "Scheduler启动，每60秒执行一次同步任务，"
        "每天09:00,12:00,21:00执行情报采集任务。"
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

