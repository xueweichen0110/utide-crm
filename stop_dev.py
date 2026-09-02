
"""
V7 停止入口
"""
from pathlib import Path
import os
import signal
import time

ROOT = Path(__file__).resolve().parent
LOG_DIR = ROOT / "logs"

STOP_FLAG = LOG_DIR / "stop.flag"
SUP_PID = LOG_DIR / "supervisor.pid"


def kill_pid_file(path):
    if not path.exists():
        return
    try:
        pid = int(path.read_text())
        os.kill(pid, signal.SIGTERM)
    except Exception:
        pass


def main():
    LOG_DIR.mkdir(exist_ok=True)

    STOP_FLAG.touch()

    time.sleep(3)

    kill_pid_file(SUP_PID)

    for name in [
        "fastapi.pid",
        "scheduler.pid",
        "wecom_bot.pid",
        "supervisor.pid"
    ]:
        try:
            (LOG_DIR / name).unlink()
        except Exception:
            pass

    print("开发环境已停止")


if __name__ == "__main__":
    main()
