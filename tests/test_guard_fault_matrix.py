"""关键故障矩阵补充：并发确认、预览后撤权/换绑、进程被强杀后的文件锁恢复。

全部离线运行：合成邮箱与内存存储；只有文件锁用例启动真实子进程，不连接数据库或邮箱。
"""
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from tests import test_mail_pilot as fixtures


class AtomicStore(fixtures.FakeStore):
    """把领取做成原子条件更新，模拟 PG 的 claim 语义。"""

    def __init__(self):
        super().__init__()
        self._lock = threading.Lock()

    def claim(self, p, mailbox, digest):
        with self._lock:
            return super().claim(p, mailbox, digest)


class ConcurrentConfirmTests(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.PilotWorkflowTests('test_own_grants_preview_exact_content_and_confirm_after_restart')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.f.store = AtomicStore()
        self.f.service.store = self.f.store

    def test_simultaneous_confirm_executes_business_side_effect_once(self):
        token = self.f.service.handle(self.f.a, self.f.request)['confirmation_token']
        barrier = threading.Barrier(2)
        outcomes, errors = [], []

        def run():
            barrier.wait(timeout=5)
            try:
                outcomes.append(self.f.service.confirm(self.f.a, token))
            except Exception as error:  # noqa: BLE001 - 期望其中一个线程被领取条件拒绝
                errors.append(error)

        threads = [threading.Thread(target=run) for _ in range(2)]
        for thread in threads: thread.start()
        for thread in threads: thread.join(timeout=10)

        self.assertEqual(len(self.f.box.appended), 1)
        self.assertEqual(len(outcomes) + len(errors), 2)
        # 并发下最多一个线程真正执行保存；另一个线程或按领取条件被拒，或只读回已保存记录。
        self.assertLessEqual(sum(1 for outcome in outcomes if outcome.get('state') == 'draft_created'), 1)
        for outcome in outcomes:
            self.assertIn(outcome.get('state'), ('draft_created', 'failed'))
        for error in errors:
            self.assertIn('已被领取或过期', str(error))
        self.assertEqual(list(self.f.store.actions.values())[0]['state'], 'draft_created')


class FactChangeAfterPreviewTests(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.PilotWorkflowTests('test_own_grants_preview_exact_content_and_confirm_after_restart')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)

    def test_revoked_mail_permission_cannot_confirm_old_preview(self):
        from app.access_control import Principal
        from fastapi import HTTPException
        token = self.f.service.handle(self.f.a, self.f.request)['confirmation_token']
        self.f.current = Principal('pilot-a', 'crm-a', 'A', frozenset({('mail:a@example.test', 'read_own')}))
        with self.assertRaises(HTTPException):
            self.f.service.confirm(self.f.a, token)
        self.assertEqual(self.f.box.appended, [])
        self.assertEqual(next(iter(self.f.store.actions.values()))['state'], 'pending')

    def test_rebound_mailbox_cannot_confirm_old_preview(self):
        from fastapi import HTTPException
        token = self.f.service.handle(self.f.a, self.f.request)['confirmation_token']
        self.f.service.authorize = lambda p, action='read': 'other@example.test'
        with self.assertRaises(HTTPException):
            self.f.service.confirm(self.f.a, token)
        self.assertEqual(self.f.box.appended, [])
        self.assertEqual(next(iter(self.f.store.actions.values()))['state'], 'pending')

    def test_changed_target_rejection_leaves_row_pending(self):
        token = self.f.service.handle(self.f.a, self.f.request)['confirmation_token']
        self.f.store.target['blocked'] = True
        with self.assertRaises(ValueError):
            self.f.service.confirm(self.f.a, token)
        self.assertEqual(self.f.box.appended, [])
        self.assertEqual(next(iter(self.f.store.actions.values()))['state'], 'pending')


LOCK_CHILD = '''
import sys, time
from pathlib import Path
from app.document_files import processing_lock
lock = Path(sys.argv[1])
with processing_lock(lock) as acquired:
    print("acquired" if acquired else "blocked", flush=True)
    if acquired:
        time.sleep(30)
'''


class ProcessingLockKillTests(unittest.TestCase):
    def test_killed_worker_releases_kernel_lock_and_lock_file_alone_is_not_execution(self):
        from app.document_files import processing_lock
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as temp:
            lock_path = Path(temp) / 'processing.lock'
            child = subprocess.Popen([sys.executable, '-c', LOCK_CHILD, str(lock_path)],
                cwd=str(root), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                env={**__import__('os').environ, 'PYTHONPATH': str(root)})
            try:
                self.assertEqual(child.stdout.readline().strip(), 'acquired')
                with processing_lock(lock_path) as acquired:
                    self.assertFalse(acquired, '活动执行者必须持有内核锁')
            finally:
                child.kill()
                child.wait(timeout=10)
                child.stdout.close()
                child.stderr.close()
            self.assertTrue(lock_path.exists(), '稳定锁文件按协议保留')
            acquired = False
            for _ in range(50):
                with processing_lock(lock_path) as value:
                    acquired = value
                if acquired:
                    break
                time.sleep(0.1)
            self.assertTrue(acquired, '进程退出后内核锁必须释放，仅凭锁文件存在不能判定仍在执行')


if __name__ == '__main__':
    unittest.main()
