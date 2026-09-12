
"""
V7 Supervisor
管理 FastAPI 和 Scheduler
"""

from pathlib import Path
import os
import sys
import time
import socket
import subprocess
import signal

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")
LOG_DIR = ROOT / "logs"
LOG_DIR.mkdir(exist_ok=True)

STOP_FLAG = LOG_DIR / "stop.flag"

FAST_PID = LOG_DIR / "fastapi.pid"
SCHED_PID = LOG_DIR / "scheduler.pid"
WECOM_BOT_PID = LOG_DIR / "wecom_bot.pid"

WATCH_INTERVAL = 1


def python_exec():
    if os.name == "nt":
        p = ROOT / ".venv" / "Scripts" / "python.exe"
    else:
        p = ROOT / ".venv" / "bin" / "python"
    return str(p if p.exists() else sys.executable)


def save_pid(path, pid):
    path.write_text(str(pid), encoding="utf-8")


def kill_pid_file(path):
    if not path.exists():
        return
    try:
        pid = int(path.read_text())
        os.kill(pid, signal.SIGTERM)
    except Exception:
        pass


def port_free():
    s = socket.socket()
    try:
        return s.connect_ex(("127.0.0.1", 8000)) != 0
    finally:
        s.close()


def start_fastapi():
    log = open(LOG_DIR / "fastapi.log", "a", encoding="utf-8")
    p = subprocess.Popen(
        [
            python_exec(),
            "-m",
            "uvicorn",
            "app.api:app",
            "--host",
            "127.0.0.1",
            "--port",
            "8000"
        ],
        cwd=ROOT,
        stdout=log,
        stderr=log
    )
    save_pid(FAST_PID, p.pid)
    return p


def start_scheduler():
    log = open(LOG_DIR / "scheduler.log", "a", encoding="utf-8")
    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW

    p = subprocess.Popen(
        [
            python_exec(),
            "scheduler_service.py"
        ],
        cwd=ROOT,
        stdout=log,
        stderr=log,
        **kwargs
    )
    save_pid(SCHED_PID, p.pid)
    return p


def start_wecom_bot():
    if not os.getenv("WECOM_AI_BOT_ID") or not os.getenv("WECOM_AI_BOT_SECRET"):
        return None
    log = open(LOG_DIR / "wecom_bot.log", "a", encoding="utf-8")
    p = subprocess.Popen(
        ["node", "wecom-bot.mjs"],
        cwd=ROOT,
        stdout=log,
        stderr=log,
    )
    save_pid(WECOM_BOT_PID, p.pid)
    return p


def snapshot():
    data = {}
    for f in ROOT.rglob("*.py"):
        if ".venv" not in str(f):
            data[str(f)] = f.stat().st_mtime_ns
    return data


def main():
    STOP_FLAG.unlink(missing_ok=True)

    fastapi = start_fastapi()
    scheduler = start_scheduler()
    wecom_bot = start_wecom_bot()

    old = snapshot()

    while True:
        time.sleep(WATCH_INTERVAL)

        if STOP_FLAG.exists():
            break

        now = snapshot()

        if now != old:
            old = now
            fastapi.terminate()
            for _ in range(20):
                if port_free():
                    break
                time.sleep(0.5)
            fastapi = start_fastapi()

        if scheduler.poll() is not None:
            scheduler = start_scheduler()

        if wecom_bot is not None and wecom_bot.poll() is not None:
            wecom_bot = start_wecom_bot()

    kill_pid_file(FAST_PID)
    kill_pid_file(SCHED_PID)
    kill_pid_file(WECOM_BOT_PID)


if __name__ == "__main__":
    main()
