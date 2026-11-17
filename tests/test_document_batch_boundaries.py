import json
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

from tests import test_document_files as documents
from tests import test_mail_batch as batches


class DocumentBoundaries(unittest.TestCase):
    def fixture(self):
        fixture = documents.FileTests('test_upload_is_generic_without_mailbox_and_read_is_cached')
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        return fixture

    def test_parser_exception_releases_lock_and_records_failure(self):
        f = self.fixture()
        identifier = f.upload()['file_id']
        f.service.parser = Mock(side_effect=RuntimeError('private error'))
        f.service.parse(f.p.userid, identifier, 'auto')
        self.assertEqual(f.service.metadata(f.p.userid, identifier)['state'], 'failed')
        directory = f.service.directory(f.p.userid, identifier)
        with documents.processing_lock(directory/'processing.lock') as acquired:
            self.assertTrue(acquired)

    def test_identity_changed_after_parse_does_not_publish_result(self):
        f = self.fixture()
        identifier = f.upload()['file_id']
        f.service.principal_loader = Mock(side_effect=[f.p, None])
        f.service.parse(f.p.userid, identifier, 'auto')
        self.assertEqual(f.service.metadata(f.p.userid, identifier)['state'], 'failed')
        self.assertFalse((f.service.directory(f.p.userid, identifier)/'result.json').exists())


class BatchBoundaries(unittest.TestCase):
    def test_legacy_done_expired_review_cannot_resume(self):
        f = batches.BatchTests('test_interrupted_legacy_done_batch_can_resume_without_duplicate_drafts')
        f.setUp()
        self.addCleanup(f.doCleanups)
        bid = f.service.upload(f.p, 'sample.xlsx', f.preview)['batch_id']
        f.service.handle(f.p, dict(action='generate', batch_id=bid, item_ids=[1]))
        f.service.handle(f.p, dict(action='review', batch_id=bid, items=[dict(id=1, version=1)]),
                         grant={'intent':'save', 'task':'original:'+bid})
        batch = f.store.batches[bid]
        batch['items'][0].update(state='failed', action_id=None)
        batch['state'] = 'done'
        batch['expires_at'] = datetime.now(timezone.utc)-timedelta(seconds=1)
        count = len(f.box.appended)
        with self.assertRaises(ValueError):
            f.service.handle(f.p, dict(action='resume', batch_id=bid))
        self.assertEqual(len(f.box.appended), count)
