"""
V7 启动入口
只负责启动后台 Supervisor，不阻塞终端
"""
from pathlib import Path
import os
import sys
import subprocess

ROOT = Path(__file__).resolve().parent
LOG_DIR = ROOT / "logs"
LOG_DIR.mkdir(exist_ok=True)

PID_FILE = LOG_DIR / "supervisor.pid"


def get_python():
    if os.name == "nt":
        p = ROOT / ".venv" / "Scripts" / "python.exe"
    else:
        p = ROOT / ".venv" / "bin" / "python"
    return str(p if p.exists() else sys.executable)


def main():
    if PID_FILE.exists():
        print("检测到已有 Supervisor，请先执行 stop_dev.py")
        return

    cmd = [get_python(), "dev_supervisor.py"]

    kwargs = {
        "cwd": ROOT,
        "stdout": open(LOG_DIR / "supervisor.log", "a", encoding="utf-8"),
        "stderr": subprocess.STDOUT,
    }

    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
    else:
        kwargs["start_new_session"] = True

    p = subprocess.Popen(cmd, **kwargs)

    PID_FILE.write_text(str(p.pid), encoding="utf-8")

    print(f"开发环境已启动，Supervisor PID: {p.pid}")


if __name__ == "__main__":
    main()
