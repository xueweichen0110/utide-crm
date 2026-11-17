"""Linux 上验证 document_files.processing_lock 的强杀恢复语义。

仅用于验收，属于测试文件，不进入生产 payload。
用法：python verify_processing_lock_linux.py <工作目录>
"""
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, '/app')
from app.document_files import processing_lock  # noqa: E402

CHILD = '''import sys, time
sys.path.insert(0, "/app")
from pathlib import Path
from app.document_files import processing_lock
with processing_lock(Path(sys.argv[1])) as ok:
    print("held" if ok else "denied", flush=True)
    if not ok:
        sys.exit(3)
    time.sleep(60)
'''


def start_holder(child_py, lock_path):
    proc = subprocess.Popen([sys.executable, child_py, str(lock_path)],
                            stdout=subprocess.PIPE, text=True)
    line = proc.stdout.readline().strip()
    return proc, line


def wait_acquire(lock_path, seconds):
    deadline = time.time() + seconds
    while time.time() < deadline:
        with processing_lock(lock_path) as ok:
            if ok:
                return True
        time.sleep(0.05)
    return False


def main():
    work = Path(sys.argv[1])
    work.mkdir(parents=True, exist_ok=True)
    child_py = work / 'lock_child.py'
    child_py.write_text(CHILD)
    lock_path = work / 'processing.lock'
    failures = []

    holder, line = start_holder(child_py, lock_path)
    if line != 'held':
        print('FAIL active holder did not acquire lock:', line)
        holder.kill()
        return 1
    with processing_lock(lock_path) as ok:
        if ok:
            failures.append('active holder 存在时仍抢到锁')
        else:
            print('PASS active holder 阻止第二个执行者')
    second, line2 = start_holder(child_py, lock_path)
    second.wait(timeout=10)
    if second.returncode != 3:
        failures.append('第二个执行者未按 denied 退出: %s' % second.returncode)
    else:
        print('PASS 第二个执行者被拒绝且未进入临界区')

    os.kill(holder.pid, signal.SIGKILL)
    holder.wait(timeout=10)
    if wait_acquire(lock_path, 5.0):
        print('PASS 持锁进程被 SIGKILL 后 5 秒内可重新获取')
    else:
        failures.append('持锁进程被 SIGKILL 后锁未释放')

    if wait_acquire(lock_path, 1.0):
        print('PASS 锁文件残留但无持有者时可直接获取（文件存在不等于执行中）')
    else:
        failures.append('残留锁文件阻止获取')

    holder2, line3 = start_holder(child_py, lock_path)
    if line3 == 'held':
        print('PASS 恢复后新执行者正常进入')
    else:
        failures.append('恢复后新执行者无法进入: %s' % line3)
    holder2.terminate()
    holder2.wait(timeout=10)

    if failures:
        for item in failures:
            print('FAIL', item)
        return 1
    print('OK processing_lock Linux 强杀与残留锁恢复符合预期')
    return 0


if __name__ == '__main__':
    sys.exit(main())
