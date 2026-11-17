import tempfile,unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from tests.test_draft_recovery import Mailbox
from app.mail.pilot import build_message

class CleanupTests(unittest.TestCase):
    def setUp(self):
        from app.mail.cleanup import CleanupService
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.actor=SimpleNamespace(userid='a');self.did='11111111-1111-4111-8111-111111111111'
        self.row={'id':self.did,'state':'draft_created','mailbox':'a@example.test','payload':{'to':'c@example.test','subject':'Test','body':'Hello'}}
        self.box=Mailbox();self.box.capabilities=(b'UIDPLUS',b'MOVE');self.box.messages[b'7']=build_message('a@example.test',self.did,self.row['payload']).as_bytes()
        self.moves=[];original=self.box.uid
        def uid(command,*args):
            if command=='MOVE':self.moves.append(args);self.box.messages.pop(args[0],None);return 'OK',[b'moved']
            return original(command,*args)
        self.box.uid=uid;self.box.list=lambda:('OK',[b'(\\Trash) "/" "Trash"'])
        self.repo=SimpleNamespace(observed=[])
        @contextmanager
        def guard(*args):yield
        self.repo.guard=guard;self.repo.observe=lambda *args:self.repo.observed.append(args)
        pilot=SimpleNamespace(principal_loader=lambda actor:self.actor,authorize=lambda *a:'a@example.test',
            connector=lambda actor:(self.box,'Drafts'),store=SimpleNamespace(draft=lambda *a:self.row))
        self.service=CleanupService(root=Path(self.tmp.name),pilot=pilot,repository=self.repo)
        self.context={'actor':'a','session':'s','task':'t'}
    def preview(self):return self.service.handle(self.actor,{'action':'preview','draft_ids':[self.did]},context=self.context)
    def test_preview_is_readonly_and_unconfirmed_cleanup_is_rejected(self):
        with patch('app.mail.auto_save.bridge_key',return_value=b'key'):preview=self.preview()
        self.assertEqual(self.moves,[]);self.assertEqual(len(preview['items']),1)
        with self.assertRaises(Exception):self.service.handle(self.actor,{'action':'confirm','job_id':preview['job_id']})
        self.assertEqual(self.moves,[])
    def test_confirm_moves_only_reviewed_uid_and_cannot_repeat(self):
        with patch('app.mail.auto_save.bridge_key',return_value=b'key'):preview=self.preview()
        grant={'actor':'a','intent':'cleanup','scope':preview['scope']}
        result=self.service.handle(self.actor,{'action':'confirm','job_id':preview['job_id']},grant=grant)
        self.assertEqual(result['state'],'completed');self.assertEqual(len(self.moves),1)
        self.assertEqual(self.moves[0][0],b'7')
        self.service.handle(self.actor,{'action':'confirm','job_id':preview['job_id']},grant=grant)
        self.assertEqual(len(self.moves),1)
    def test_edited_after_preview_is_not_moved(self):
        with patch('app.mail.auto_save.bridge_key',return_value=b'key'):preview=self.preview()
        self.box.messages[b'7']=self.box.messages[b'7'].replace(b'Hello',b'Changed')
        result=self.service.handle(self.actor,{'action':'confirm','job_id':preview['job_id']},grant={'actor':'a','intent':'cleanup','scope':preview['scope']})
        self.assertNotEqual(result['state'],'completed');self.assertEqual(self.moves,[])
