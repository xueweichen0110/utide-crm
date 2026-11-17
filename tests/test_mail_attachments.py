import hashlib,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from email import policy
from email.parser import BytesParser
from unittest.mock import patch
from app.document_files import FileService
from app.mail.pilot import build_message

class AttachmentTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.files=FileService(root=Path(self.tmp.name)/'files',parser=lambda *a:(_ for _ in ()).throw(AssertionError('must not parse')))
        self.actor=SimpleNamespace(userid='a');self.content=b'%PDF-1.4\noriginal bytes\n'
        self.upload=self.files.upload(self.actor,'catalogue.pdf',self.content)
    def store(self):
        from app.mail.attachments import AttachmentStore
        return AttachmentStore(root=Path(self.tmp.name)/'bound',files=self.files)
    def test_original_freezes_without_parse_and_survives_source_expiry(self):
        store=self.store();items=store.freeze('a',[self.upload['file_id']])
        self.assertEqual(items[0]['filename'],'catalogue.pdf')
        self.assertEqual(items[0]['size'],len(self.content))
        self.assertEqual(store.load(items[0]),self.content)
        source=self.files.directory('a',self.upload['file_id'])/'source.pdf';source.unlink()
        self.assertEqual(store.load(items[0]),self.content)
    def test_cross_user_and_tampered_original_are_rejected(self):
        store=self.store()
        with self.assertRaises(Exception):store.freeze('b',[self.upload['file_id']])
        (self.files.directory('a',self.upload['file_id'])/'source.pdf').write_bytes(b'%PDF-tampered')
        with self.assertRaises(ValueError):store.freeze('a',[self.upload['file_id']])
    def test_mime_preserves_original_bytes_and_sourced_manifest(self):
        store=self.store();items=store.freeze('a',[self.upload['file_id']])
        payload={'to':'client@example.test','subject':'S','body':'Hello','attachments':items}
        with patch('app.mail.attachments.DEFAULT_STORE',store):
            message=build_message('own@example.test','11111111-1111-4111-8111-111111111111',payload)
        parsed=BytesParser(policy=policy.default).parsebytes(message.as_bytes())
        parts=list(parsed.iter_attachments());self.assertEqual(len(parts),1)
        self.assertEqual(parts[0].get_payload(decode=True),self.content)
        self.assertEqual(parts[0].get_filename(),'catalogue.pdf')
        from app.mail.draft_recovery import parse_live
        old={'id':'11111111-1111-4111-8111-111111111111','mailbox':'own@example.test','payload':payload}
        live=parse_live(message.as_bytes(),old)
        self.assertEqual(live['payload']['attachments'],items)
        parts[0].set_payload('changed')
        with self.assertRaises(ValueError):parse_live(parsed.as_bytes(),old)
    def test_frozen_blob_tamper_and_duplicate_ids_are_rejected(self):
        store=self.store()
        with self.assertRaises(ValueError):store.freeze('a',[self.upload['file_id']]*2)
        item=store.freeze('a',[self.upload['file_id']])[0]
        (store.root/item['owner_tag']/item['sha256']).write_bytes(b'changed')
        with self.assertRaises(ValueError):store.load(item)
