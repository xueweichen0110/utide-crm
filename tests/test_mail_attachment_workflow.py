import tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from email import policy
from email.parser import BytesParser
from app.document_files import FileService
from app.mail.attachments import AttachmentStore
from tests import test_mail_auto_save as auto
from app.mail.pilot import PilotService
from app.mail.sending import SendingService
from tests.test_mail_sending import Ledger

class AttachmentWorkflowTests(unittest.TestCase):
    setUp=auto.AutoSaveDraftTests.setUp
    def test_uncertain_written_draft_can_be_verified_without_mutating_ledger(self):
        self.prepare();self.box.response=lambda key:(key,[b'42'])
        saved=self.pilot.save_reviewed(self.p,{**self.draft,'attachment_ids':[self.file_id]})
        row=next(r for r in self.store.actions.values() if r['id']==saved['draft_id'])
        row['state']='outcome_unknown';self.box.source=self.box.appended[-1]
        with patch('app.mail.draft_merge.bridge_key',return_value=b'synthetic'):
            result=self.pilot.handle(self.p,{'action':'draft_read','edit_id':saved['draft_id']})
        self.assertEqual(result['state'],'draft_read')
        self.assertEqual(result['record_state'],'outcome_unknown')
        self.assertFalse(result['editable'])
        self.assertEqual(result['attachments'][0]['size'],len(self.content))
        self.assertNotIn('revision',result)
        self.assertEqual(row['state'],'outcome_unknown');self.assertEqual(len(self.box.appended),1)

    def test_old_draft_read_reports_unresolved_successor_and_blocks_more_edits(self):
        saved=self.pilot.save_reviewed(self.p,self.draft)
        self.box.source=self.box.appended[-1]
        linked={saved['draft_id']:{'id':'uncertain-successor','state':'outcome_unknown','depth':1}}
        with patch.object(self.store,'draft_links',return_value=linked),patch('app.mail.draft_merge.bridge_key',return_value=b'synthetic'):
            result=self.pilot.handle(self.p,{'action':'draft_read','edit_id':saved['draft_id']})
            self.assertEqual(result['related_version']['id'],'uncertain-successor')
            self.assertFalse(result['editable'])
            edit=self.pilot.save_reviewed(self.p,{**self.draft,'edit_id':saved['draft_id'],'body':'Changed'})
            self.assertEqual(edit['error_code'],'draft_reconciliation_required')
        self.assertEqual(len(self.box.appended),1)
    def send_grant(self,service,preview):
        import hashlib
        row=service.store.rows[preview['send_id']]
        return {'actor':self.p.userid,'intent':'send','session':'s','jti':'turn',
            'scope':{'draft_id':str(row['draft_id']),'raw_hash':row['snapshot']['raw_hash'],
                'subject_hash':hashlib.sha256(''.join(row['snapshot']['payload']['subject'].split()).encode()).hexdigest()}}
    def prepare(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.files=FileService(root=Path(self.tmp.name)/'files')
        self.attachments=AttachmentStore(root=Path(self.tmp.name)/'bound',files=self.files)
        patcher=patch('app.mail.attachments.DEFAULT_STORE',self.attachments);patcher.start();self.addCleanup(patcher.stop)
        self.content=b'%PDF-1.4\n'+b'attachment-content'*20000
        self.file_id=self.files.upload(self.p,'catalogue.pdf',self.content)['file_id']
    def test_save_read_edit_and_send_same_original_attachment(self):
        self.prepare()
        # The normal test mailbox supplies UIDPLUS but not UIDVALIDITY.
        self.box.response=lambda key:(key,[b'42'])
        result=self.pilot.save_reviewed(self.p,{**self.draft,'attachment_ids':[self.file_id]})
        self.assertEqual(result['state'],'draft_created')
        self.assertEqual(result['attachments'][0]['filename'],'catalogue.pdf')
        self.box.source=self.box.appended[0]
        current=self.pilot.live_snapshot(self.p,'a@example.test',self.store.draft(self.p,'a@example.test',result['draft_id']))
        self.assertEqual(current['payload']['attachments'][0]['size'],len(self.content))
        with patch('app.mail.draft_merge.bridge_key',return_value=b'synthetic-test-key'):
            read=self.pilot.handle(self.p,{'action':'draft_read','edit_id':result['draft_id']})
        self.assertEqual(read['attachments'][0]['filename'],'catalogue.pdf')
        self.assertEqual(read['attachments'][0]['size'],len(self.content))
        edited=self.pilot.save_reviewed(self.p,{**self.draft,'edit_id':result['draft_id'],'body':'Updated content'})
        self.assertEqual(edited['state'],'draft_created')
        self.box.source=self.box.appended[-1]
        calls=[]
        sender=SendingService(Ledger(),self.pilot,lambda actor:self.p,lambda *args:calls.append(args) or {'state':'accepted'})
        with patch.dict('os.environ',{'UTIDE_MAIL_SEND_ENABLED':'1'}):
            preview=sender.handle(self.p,{'action':'preview','draft_id':edited['draft_id']})
            self.assertEqual(preview['attachments'][0]['filename'],'catalogue.pdf')
            sent=sender.handle(self.p,{'action':'send','send_id':preview['send_id']},
                self.send_grant(sender,preview))
        self.assertEqual(sent['state'],'accepted')
        message=BytesParser(policy=policy.default).parsebytes(calls[0][1])
        self.assertEqual(list(message.iter_attachments())[0].get_payload(decode=True),self.content)
    def test_changed_mailbox_attachment_after_preview_blocks_send(self):
        self.prepare();self.box.response=lambda key:(key,[b'42'])
        saved=self.pilot.save_reviewed(self.p,{**self.draft,'attachment_ids':[self.file_id]})
        self.box.source=self.box.appended[-1];calls=[]
        service=SendingService(Ledger(),self.pilot,lambda actor:self.p,lambda *args:calls.append(args))
        with patch.dict('os.environ',{'UTIDE_MAIL_SEND_ENABLED':'1'}):
            preview=service.handle(self.p,{'action':'preview','draft_id':saved['draft_id']})
            parsed=BytesParser(policy=policy.default).parsebytes(self.box.source)
            part=list(parsed.iter_attachments())[0];part.set_payload('tampered')
            self.box.source=parsed.as_bytes()
            with self.assertRaises(ValueError):service.handle(self.p,{'action':'send','send_id':preview['send_id']},
                self.send_grant(service,preview))
        self.assertEqual(calls,[])
