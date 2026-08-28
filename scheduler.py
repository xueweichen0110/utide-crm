# #!/usr/bin/env python3
# # scheduler.py - 每5分钟执行一次数据库到企业微信智能表格的同步
# import logging
# import time
# import sys
# from apscheduler.schedulers.background import BackgroundScheduler
# from apscheduler.executors.pool import ThreadPoolExecutor
# from apscheduler.events import EVENT_JOB_ERROR, EVENT_JOB_EXECUTED
# import os
# # 导入主同步函数
# from run_sync import main
# LOG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sync_scheduler.log")
# # ---------- 配置日志 ----------
# logging.basicConfig(
#     level=logging.INFO,
#     format="%(asctime)s [%(levelname)s] %(message)s",
#     handlers=[
#         logging.FileHandler(LOG_FILE, encoding="utf-8"),
#         logging.StreamHandler(sys.stdout)  # 输出到控制台（可被重定向到文件）
#     ]
# )
# logger = logging.getLogger(__name__)
#
# # ---------- 任务函数 ----------
# def sync_job():
#     """定时执行同步任务，捕获异常并记录日志"""
#     logger.info("开始执行同步任务...")
#     try:
#         main()
#         logger.info("同步任务完成。")
#     except Exception as e:
#         logger.exception("同步任务异常: %s", e)
#
# # ---------- 调度器设置 ----------
# def start_scheduler():
#     # 使用单线程池，保证同一时间只有一个任务运行（避免重叠）
#     executors = {"default": ThreadPoolExecutor(max_workers=1)}
#     scheduler = BackgroundScheduler(executors=executors)
#
#     # 每5分钟执行一次；如果任务执行超过5分钟，则跳过本次（coalesce=True）
#     scheduler.add_job(
#         sync_job,
#         "interval",
#         minutes=5,
#         id="sync_job",
#         replace_existing=True,
#         coalesce=True,
#         misfire_grace_time=30   # 允许延迟30秒，超过则跳过
#     )
#
#     # 可选：记录任务执行结果
#     def job_listener(event):
#         if event.exception:
#             logger.error(f"任务执行失败: {event.exception}")
#         else:
#             logger.debug("任务执行成功")
#     scheduler.add_listener(job_listener, EVENT_JOB_EXECUTED | EVENT_JOB_ERROR)
#
#     scheduler.start()
#     logger.info("调度器已启动，每5分钟执行一次同步。按 Ctrl+C 停止。")
#     return scheduler
#
# # ---------- 主入口 ----------
# if __name__ == "__main__":
#     scheduler = start_scheduler()
#     try:
#         # 保持主线程运行
#         while True:
#             time.sleep(1)
#     except KeyboardInterrupt:
#         scheduler.shutdown()
#         logger.info("调度器已停止。")



#!/usr/bin/env python3
# scheduler.py - 每5分钟执行一次数据库到企业微信智能表格的同步
import logging
import time
import sys
import os
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.executors.pool import ThreadPoolExecutor
from apscheduler.events import EVENT_JOB_ERROR, EVENT_JOB_EXECUTED

from run_sync import main

# ---------- 获取当前脚本所在目录 ----------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_FILE = os.path.join(BASE_DIR, "sync_scheduler.log")
PID_FILE = os.path.join(BASE_DIR, "scheduler.pid")

# ---------- 配置日志：同时输出到控制台和文件 ----------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE, encoding="utf-8"),
        logging.StreamHandler(sys.stdout)  # 如果使用 python 前台运行，仍可看到输出
    ]
)
logger = logging.getLogger(__name__)

# ---------- 将当前进程 PID 写入文件 ----------
def write_pid():
    with open(PID_FILE, "w") as f:
        f.write(str(os.getpid()))
    logger.info(f"进程 PID 已写入 {PID_FILE}")

# ---------- 任务函数 ----------
def sync_job():
    """定时执行同步任务，捕获异常并记录日志"""
    logger.info("开始执行同步任务...")
    try:
        main()
        logger.info("同步任务完成。")
    except Exception as e:
        logger.exception("同步任务异常: %s", e)

# ---------- 调度器设置 ----------
def start_scheduler():
    executors = {"default": ThreadPoolExecutor(max_workers=1)}
    scheduler = BackgroundScheduler(executors=executors)

    scheduler.add_job(
        sync_job,
        "interval",
        seconds=60,
        id="sync_job",
        replace_existing=True,
        coalesce=True,
        misfire_grace_time=30
    )

    def job_listener(event):
        if event.exception:
            logger.error(f"任务执行失败: {event.exception}")
        else:
            logger.debug("任务执行成功")
    scheduler.add_listener(job_listener, EVENT_JOB_EXECUTED | EVENT_JOB_ERROR)

    scheduler.start()
    logger.info("调度器已启动，每60秒执行一次同步。")
    return scheduler

# ---------- 主入口 ----------
if __name__ == "__main__":
    write_pid()
    scheduler = start_scheduler()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        scheduler.shutdown()
        logger.info("调度器已停止。")
        # 可选：删除 PID 文件
        if os.path.exists(PID_FILE):
            os.remove(PID_FILE)