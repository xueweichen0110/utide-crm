import unittest
from unittest.mock import patch
from tests import test_mail_pilot as pilot_tests


class DraftMergeTests(unittest.TestCase):
    def test_non_overlapping_edits_preserve_both_versions(self):
        from app.mail.draft_merge import merge_text
        self.assertEqual(merge_text('date\n\nnotes','date\n\nmanual notes','new date\n\nnotes'),'new date\n\nmanual notes')

    def test_overlapping_edits_conflict_instead_of_overwriting(self):
        from app.mail.draft_merge import merge_text,MergeConflict
        with self.assertRaises(MergeConflict):merge_text('Monday','Tuesday','Wednesday')

    def test_signature_append_and_blank_line_do_not_conflict_with_adjacent_body_edits(self):
        from app.mail.draft_merge import merge_text
        self.assertEqual(merge_text('Hello,\nOriginal.\nQuestion?',
            'Hello,\n\nOriginal.\nQuestion?\n\nNep\nSite',
            'Hello,\nUpdated.\nBetter question?'),
            'Hello,\n\nUpdated.\nBetter question?\n\nNep\nSite')

    def test_different_insertions_at_the_same_position_still_conflict(self):
        from app.mail.draft_merge import merge_text,MergeConflict
        with self.assertRaises(MergeConflict):merge_text('Hello\nBody','Hello\nFirst\nBody','Hello\nSecond\nBody')

    def test_unchanged_request_preserves_manual_content(self):
        from app.mail.draft_merge import merge_text
        self.assertEqual(merge_text('old','human','old'),'human')
        self.assertEqual(merge_text('old','human','human'),'human')

    def test_revision_is_scoped_expiring_and_conflict_requires_new_turn(self):
        from app.mail.draft_merge import issue_revision,verify_revision
        with patch('app.mail.draft_merge.bridge_key',return_value=b'test-only'):
            token=issue_revision('a','draft','7','hash',{'session':'s','jti':'turn1'},conflict=True,now=100)
            grant={'session':'s','jti':'turn2'}
            self.assertEqual(verify_revision(token,'a','draft',grant,now=101)['hash'],'hash')
            for actor,draft,g,t in [('b','draft',grant,101),('a','other',grant,101),
                ('a','draft',{'session':'x','jti':'turn2'},101),('a','draft',{'session':'s','jti':'turn1'},101),
                ('a','draft',grant,701)]:
                with self.assertRaises(ValueError):verify_revision(token,actor,draft,g,now=t)
            with self.assertRaises(ValueError):verify_revision(token+'x','a','draft',grant,now=101)


class LiveDraftWorkflowTests(unittest.TestCase):
    setUp=pilot_tests.PilotWorkflowTests.setUp
    def existing(self,body='date\n\nnotes'):
        request={**self.request,'body':body}
        preview=self.service.handle(self.a,request)
        saved=self.service.confirm(self.a,preview['confirmation_token'])
        self.box.source=self.box.appended[0]
        return request,saved

    def test_save_merges_non_overlapping_manual_change_without_extra_confirmation(self):
        request,saved=self.existing()
        self.box.source=self.box.source.replace(b'notes',b'manual notes')
        result=self.service.save_reviewed(self.a,{**request,'body':'new date\n\nnotes','edit_id':saved['draft_id']})
        self.assertEqual(result['state'],'draft_created')
        self.assertTrue(result['merged_with_mailbox'])
        self.assertIn(b'new date',self.box.appended[-1]);self.assertIn(b'manual notes',self.box.appended[-1])

    @patch('app.mail.draft_merge.bridge_key',return_value=b'test-only')
    def test_conflict_writes_nothing_and_next_turn_uses_live_revision(self,_key):
        request,saved=self.existing('Monday')
        self.box.source=self.box.source.replace(b'Monday',b'Tuesday')
        first={'intent':'save','session':'s','jti':'first'}
        data={**request,'body':'Wednesday','edit_id':saved['draft_id']}
        result=self.service.save_reviewed(self.a,data,grant=first)
        self.assertEqual(result['error_code'],'draft_merge_conflict')
        self.assertEqual(result['conflict_fields'],['body'])
        self.assertEqual(len(self.store.actions),1);self.assertEqual(len(self.box.appended),1)
        choice={**data,'revision':result['revision']}
        self.assertEqual(self.service.save_reviewed(self.a,choice,grant=first)['state'],'failed')
        chosen=self.service.save_reviewed(self.a,choice,grant={**first,'jti':'second'})
        self.assertEqual(chosen['state'],'draft_created')

    @patch('app.mail.draft_merge.bridge_key',return_value=b'test-only')
    def test_read_is_readonly_and_revision_detects_changes_before_save(self,_key):
        request,saved=self.existing('Monday')
        report=self.service.handle(self.a,{'action':'draft_read','edit_id':saved['draft_id']})
        self.assertEqual(report['data']['body'],'Monday')
        self.assertEqual(len(self.box.appended),1);self.assertEqual(len(self.store.actions),1)
        self.box.source=self.box.source.replace(b'Monday',b'Tuesday')
        result=self.service.save_reviewed(self.a,{**request,'body':'Wednesday','edit_id':saved['draft_id'],'revision':report['revision']})
        self.assertEqual(result['error_code'],'draft_version_changed')
        self.assertEqual(len(self.box.appended),1)

    def test_mailbox_change_between_merge_and_execution_stops(self):
        request,saved=self.existing('Monday')
        original=self.service.connector;calls=[]
        def connect(actor):
            calls.append(actor)
            if len(calls)==2:self.box.source=self.box.source.replace(b'Monday',b'Tuesday')
            return original(actor)
        self.service.connector=connect
        result=self.service.save_reviewed(self.a,{**request,'body':'Wednesday','edit_id':saved['draft_id']})
        self.assertEqual(result['error_code'],'draft_content_changed')
        self.assertEqual(len(self.box.appended),1)

    def test_preview_merges_but_does_not_persist_or_append(self):
        request,saved=self.existing()
        self.box.source=self.box.source.replace(b'notes',b'manual notes')
        report=self.service.preview_only(self.a,{**request,'body':'new date\n\nnotes','edit_id':saved['draft_id']})
        self.assertEqual(report['state'],'preview_only')
        self.assertIn('manual notes',report['message'])
        self.assertEqual(len(self.store.actions),1);self.assertEqual(len(self.box.appended),1)

    def test_channel_edit_with_body_only_keeps_subject_and_recipient(self):
        """The channel sends only the changed field; the rest must survive."""
        _,saved=self.existing('date\n\nnotes')
        self.box.source=self.box.source.replace(b'notes',b'manual notes')
        result=self.service.save_reviewed(self.a,{'action':'draft','edit_id':saved['draft_id'],
            'body':'new date\n\nnotes'})
        self.assertEqual(result['state'],'draft_created')
        self.assertEqual(result['data']['subject'],self.request['subject'])
        self.assertEqual(result['data']['to'],self.request['to'])
        self.assertIn('new date',result['data']['body'])
        self.assertIn('manual notes',result['data']['body'])
        self.assertEqual(len(self.box.appended),2)

    def test_channel_edit_with_subject_only_keeps_body(self):
        _,saved=self.existing('date\n\nnotes')
        result=self.service.save_reviewed(self.a,{'action':'draft','edit_id':saved['draft_id'],
            'subject':'Renamed'})
        self.assertEqual(result['state'],'draft_created')
        self.assertEqual(result['data']['subject'],'Renamed')
        self.assertEqual(result['data']['body'],'date\n\nnotes')

    def test_channel_edit_keeps_linked_target_and_thread(self):
        """Omitting structural fields must not drop the CRM link or reply headers."""
        _,saved=self.existing()
        result=self.service.save_reviewed(self.a,{'action':'draft','edit_id':saved['draft_id'],
            'body':'changed'})
        self.assertEqual(result['state'],'draft_created')
        stored=next(row for row in self.store.actions.values() if str(row['id'])==saved['draft_id'])
        self.assertEqual(stored['payload'].get('target_kind'),self.request['target_kind'])
        self.assertEqual(stored['payload'].get('target_id'),self.request['target_id'])
        self.assertEqual(stored['payload'].get('to'),self.request['to'])

    def test_channel_edit_without_any_field_is_rejected(self):
        _,saved=self.existing()
        with self.assertRaises(ValueError):
            self.service.save_reviewed(self.a,{'action':'draft','edit_id':saved['draft_id']})
        self.assertEqual(len(self.box.appended),1)

    def test_channel_edit_with_explicit_empty_body_is_rejected(self):
        _,saved=self.existing()
        with self.assertRaises(ValueError):
            self.service.save_reviewed(self.a,{'action':'draft','edit_id':saved['draft_id'],'body':'   '})
        self.assertEqual(len(self.box.appended),1)

    def test_changed_during_append_never_deletes_old_or_retries(self):
        request,saved=self.existing('Monday')
        append=self.box.append
        def concurrent(*args):
            result=append(*args)
            self.box.source=self.box.source.replace(b'Monday',b'Tuesday')
            return result
        self.box.append=concurrent
        report=self.service.save_reviewed(self.a,{**request,'body':'Wednesday','edit_id':saved['draft_id']})
        self.assertEqual(report['state'],'outcome_unknown')
        self.assertFalse(any(c[0]=='STORE' for c in self.box.commands))
        self.assertEqual(len(self.box.appended),2)

    def test_current_draft_read_rejects_other_user_before_mailbox_access(self):
        from fastapi import HTTPException
        request,saved=self.existing()
        with patch.object(self.service,'connector') as connector:
            with self.assertRaises(HTTPException):self.service.handle(self.b,{'action':'draft_read','edit_id':saved['draft_id']})
        connector.assert_not_called()

    def test_manual_subject_and_recipient_survive_unrelated_body_edit(self):
        from email import policy
        from email.parser import BytesParser
        request,saved=self.existing()
        # Ordinary mail has no CRM target; an added recipient is a valid manual change.
        original=next(row for row in self.store.actions.values() if row['id']==saved['draft_id'])
        original['payload'].pop('target_kind');original['payload'].pop('target_id')
        request.pop('target_kind');request.pop('target_id')
        message=BytesParser(policy=policy.default).parsebytes(self.box.source)
        message.replace_header('Subject','Human subject')
        message.replace_header('To','manual@example.test')
        self.box.source=message.as_bytes()
        result=self.service.save_reviewed(self.a,{**request,'body':'new date\n\nnotes','edit_id':saved['draft_id']})
        self.assertEqual(result['state'],'draft_created')
        self.assertEqual(result['data']['subject'],'Human subject')
        self.assertEqual(result['data']['to'],'manual@example.test')
