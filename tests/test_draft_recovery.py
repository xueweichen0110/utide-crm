from email import policy
from email.parser import BytesParser
from html import escape
import unittest
from unittest.mock import patch

from tests import test_mail_pilot as pilot_tests

BODY="Hello,\n\nWe manufacture peptides and provide analytical documents for your sourcing review.\nAre you the appropriate person to contact about peptide sourcing?"

class ClientAddressEncodingTests(unittest.TestCase):
    def test_quoted_encoded_display_names_keep_exact_envelope(self):
        from app.mail.draft_recovery import _headers_match
        raw=b'From: "=?utf-8?b?TmVw?=" <a@example.test>\nTo: "=?utf-8?b?U2FpbG9y?=" <client@example.test>\nSubject: Test\n\n'
        actual=BytesParser(policy=policy.default).parsebytes(raw)
        expected=BytesParser(policy=policy.default).parsebytes(b'From: a@example.test\nTo: client@example.test\nSubject: Test\n\n')
        self.assertTrue(actual['From'].defects)
        self.assertEqual(_headers_match(actual,expected),'client@example.test')
        changed=BytesParser(policy=policy.default).parsebytes(raw.replace(b'client@example.test',b'other@example.test'))
        with self.assertRaises(ValueError):_headers_match(changed,expected)

    def test_other_malformed_addresses_remain_rejected(self):
        from app.mail.draft_recovery import _addresses
        actual=BytesParser(policy=policy.default).parsebytes(b'To: broken@@example.test\n\n')
        with self.assertRaises(ValueError):_addresses(actual,'To')


class Mailbox:
    capabilities=(b'UIDPLUS',)
    def __init__(self):
        self.messages={};self.deleted=set();self.commands=[];self.validity=b'42';self.appended=[];self.after_append=None
    def select(self,*args,**kwargs):return 'OK',[]
    def response(self,name):return name,[self.validity]
    def logout(self):pass
    def append(self,folder,flags,date,raw):
        uid=str(max([int(n) for n in self.messages] or [6])+1).encode()
        self.messages[uid]=raw;self.appended.append(raw)
        if self.after_append:self.after_append()
        return 'OK',[b'created']
    def uid(self,command,*args):
        self.commands.append((command,args))
        live=[n for n in self.messages if n not in self.deleted]
        if command=='SEARCH':
            if 'HEADER' in args:
                live=[n for n in live if str(BytesParser(policy=policy.default).parsebytes(self.messages[n]).get('X-Utide-Draft-ID',''))==str(args[-1])]
            elif 'UID' in args:live=[n for n in live if n.decode()==str(args[-1])]
            return 'OK',[b' '.join(live)]
        if command=='FETCH':
            raw=self.messages.get(args[0],b'')
            if 'HEADER' in args[1]:raw=raw.split(b'\n\n')[0]+b'\n\n'
            return 'OK',[(b'UID '+args[0],raw)]
        if command=='STORE':self.deleted.add(args[0])
        if command=='EXPUNGE':self.messages.pop(args[0],None)
        return 'OK',[]


class DraftRecoveryTests(unittest.TestCase):
    setUp=pilot_tests.PilotWorkflowTests.setUp

    def test_short_manually_edited_unique_draft_rebinds_and_replaces_original(self):
        self.box=Mailbox();self.service.connector=lambda _actor:(self.box,'Drafts')
        request={'action':'draft','to':'client@example.test','subject':'Short rewrite',
                 'body':'第一段：产品。\n\n第二段：周五。'}
        saved=self.service.save_reviewed(self.a,request)
        message=BytesParser(policy=policy.default).parsebytes(self.box.messages[b'7'])
        del message['X-Utide-Draft-ID']
        message.replace_header('Message-ID','<client-rewritten@example.test>')
        message.set_content(request['body'].replace('周五','周六'))
        raw=message.as_bytes().replace(b'From: a@example.test',b'From: "=?utf-8?b?TmVw?=" <a@example.test>')
        raw=raw.replace(b'To: client@example.test',b'To: "=?utf-8?b?U2FpbG9y?=" <client@example.test>')
        self.assertTrue(BytesParser(policy=policy.default).parsebytes(raw)['From'].defects)
        self.box.messages[b'7']=raw
        result=self.service.save_reviewed(self.a,{**request,'edit_id':saved['draft_id'],
            'body':request['body'].replace('产品。','产品已更新。')})
        self.assertEqual(result['state'],'draft_created',result)
        self.assertIn('产品已更新',result['data']['body'])
        self.assertIn('周六',result['data']['body'])
        self.assertEqual(len(self.box.messages),1)
        self.assertIn(('EXPUNGE',(b'7',)),self.box.commands)

    def existing(self):
        self.store=pilot_tests.FakeStore();self.service.store=self.store
        self.box=Mailbox();self.service.connector=lambda _actor:(self.box,'Drafts')
        request={'action':'draft','to':'','subject':'Sourcing','body':BODY}
        saved=self.service.save_reviewed(self.a,request)
        raw=self.box.messages[b'7']
        message=BytesParser(policy=policy.default).parsebytes(raw)
        del message['X-Utide-Draft-ID'];message.replace_header('Message-ID','<rewritten@example.test>')
        message.replace_header('From','Nep <a@example.test>');message['To']=''
        message.set_content(BODY+'\n\nNep\nUtideBio.com')
        html=''.join('<div>'+escape(line)+'</div>' for line in BODY.splitlines() if line)+ '<div style="color:blue">Nep<br><a href="https://utidebio.com">UtideBio.com</a></div>'
        message.add_alternative(html,subtype='html')
        self.box.messages[b'7']=message.as_bytes()
        return request,saved

    def test_rewritten_draft_is_merged_and_html_signature_preserved(self):
        request,saved=self.existing()
        result=self.service.save_reviewed(self.a,{**request,'body':BODY.replace('manufacture','supply'),
                                                  'edit_id':saved['draft_id']})
        self.assertEqual(result['state'],'draft_created',result)
        self.assertTrue(result['merged_with_mailbox'])
        self.assertEqual(set(result['data']),{'subject','to','body'})
        self.assertIn('Nep\nUtideBio.com',result['data']['body'])
        actual=BytesParser(policy=policy.default).parsebytes(self.box.appended[-1])
        self.assertIn('supply',actual.get_body(preferencelist=('plain',)).get_content())
        html=actual.get_body(preferencelist=('html',)).get_content()
        self.assertIn('supply',html)
        self.assertIn('<div style="color:blue">Nep<br><a href="https://utidebio.com">UtideBio.com</a></div>',html)
        self.assertEqual(str(actual['X-Utide-Draft-ID']),result['draft_id'])
        self.assertEqual(len(self.box.messages),1)
        self.assertIn(('EXPUNGE',(b'7',)),self.box.commands)

    def test_duplicate_recovery_candidates_never_append_or_delete(self):
        request,saved=self.existing();self.box.messages[b'8']=self.box.messages[b'7']
        result=self.service.save_reviewed(self.a,{**request,'edit_id':saved['draft_id']})
        self.assertEqual(result.get('error_code'),'draft_ambiguous',result)
        self.assertEqual(len(self.box.appended),1)
        self.assertFalse(self.box.deleted)

    def test_changed_recipient_or_thread_or_attachments_cannot_recover(self):
        for mode in ('recipient','thread','attachment','other_draft_id'):
            with self.subTest(mode=mode):
                request,saved=self.existing()
                message=BytesParser(policy=policy.default).parsebytes(self.box.messages[b'7'])
                if mode=='recipient':message.replace_header('To','other@example.test')
                if mode=='body':message.get_body(preferencelist=('plain',)).set_content('Different body')
                if mode=='thread':message['In-Reply-To']='<other@example.test>'
                if mode=='attachment':message.add_attachment(b'private',maintype='application',subtype='octet-stream')
                if mode=='other_draft_id':message['X-Utide-Draft-ID']='another-action'
                self.box.messages[b'7']=message.as_bytes()
                result=self.service.save_reviewed(self.a,{**request,'edit_id':saved['draft_id']})
                self.assertNotEqual(result['state'],'draft_created',result)
                self.assertEqual(len(self.box.appended),1)

    def test_changed_during_append_leaves_original_and_unknown_result(self):
        request,saved=self.existing()
        self.box.after_append=lambda:self.box.messages.__setitem__(b'7',self.box.messages[b'7']+b'changed')
        result=self.service.save_reviewed(self.a,{**request,'body':BODY.replace('manufacture','supply'),'edit_id':saved['draft_id']})
        self.assertEqual(result['state'],'outcome_unknown',result)
        self.assertFalse(self.box.deleted)
        self.assertTrue(result['write_progress']['append_accepted'])
        self.assertFalse(result['write_progress']['old_expunged'])
        self.assertEqual(result['write_progress']['stage'],'recheck_original')

    def test_delete_failure_identifies_both_versions_and_never_repeats_append(self):
        request,saved=self.existing()
        original_uid=self.box.uid
        def fail_delete(command,*args):
            if command=='STORE':return 'NO',[b'synthetic rejection']
            return original_uid(command,*args)
        self.box.uid=fail_delete
        result=self.service.save_reviewed(self.a,{**request,'body':BODY.replace('manufacture','supply'),'edit_id':saved['draft_id']})
        self.assertEqual(result['state'],'outcome_unknown')
        self.assertEqual(result['edit_id'],saved['draft_id'])
        self.assertNotEqual(result['draft_id'],saved['draft_id'])
        self.assertEqual(result['write_progress']['stage'],'mark_original_deleted')
        row=next(r for r in self.store.actions.values() if r['id']==result['draft_id'])
        self.service.execute_reviewed_action(self.a,'a@example.test',row)
        self.assertEqual(len(self.box.appended),2)

    @patch('app.mail.draft_merge.bridge_key',return_value=b'synthetic')
    def test_read_and_revision_reject_mailbox_uidvalidity_change(self,_key):
        request,saved=self.existing()
        read=self.service.handle(self.a,{'action':'draft_read','edit_id':saved['draft_id']})
        self.assertIn('revision',read,read)
        self.box.validity=b'43'
        result=self.service.save_reviewed(self.a,{**request,'edit_id':saved['draft_id'],'revision':read['revision']})
        self.assertEqual(result.get('error_code'),'draft_version_changed',result)
        self.assertEqual(len(self.box.appended),1)

    def test_confirmation_preview_includes_manual_signature_and_preserves_html(self):
        request,saved=self.existing()
        preview=self.service.handle(self.a,{**request,'body':BODY.replace('manufacture','supply'),'edit_id':saved['draft_id']})
        self.assertIn('Nep',preview['message'])
        result=self.service.confirm(self.a,preview['confirmation_token'])
        self.assertEqual(result['state'],'draft_created',result)
        self.assertIn('style="color:blue"',BytesParser(policy=policy.default).parsebytes(self.box.appended[-1]).get_body(preferencelist=('html',)).get_content())

    def test_second_edit_of_restored_draft_keeps_html(self):
        request,saved=self.existing()
        first=self.service.save_reviewed(self.a,{**request,'body':BODY.replace('manufacture','supply'),'edit_id':saved['draft_id']})
        second=self.service.save_reviewed(self.a,{**request,'body':first['data']['body'].replace('analytical','quality'),
                                               'edit_id':first['draft_id']})
        self.assertEqual(second['state'],'draft_created',second)
        self.assertEqual(len(self.box.messages),1)
        message=BytesParser(policy=policy.default).parsebytes(self.box.appended[-1])
        self.assertIn('quality',message.get_body(preferencelist=('html',)).get_content())
        self.assertIn('UtideBio.com',second['data']['body'])

    def test_webmail_trailing_blank_lines_do_not_break_followup_edit(self):
        request,saved=self.existing()
        message=BytesParser(policy=policy.default).parsebytes(self.box.messages[b'7'])
        message.get_body(preferencelist=('plain',)).set_content(BODY+'\n\nNep\nUtideBio.com\n\n')
        self.box.messages[b'7']=message.as_bytes()
        first=self.service.save_reviewed(self.a,{**request,'body':BODY.replace('manufacture','supply'),'edit_id':saved['draft_id']})
        self.assertEqual(first['state'],'draft_created',first)
        second=self.service.save_reviewed(self.a,{**request,'body':first['data']['body'].replace('analytical','quality'),'edit_id':first['draft_id']})
        self.assertEqual(second['state'],'draft_created',second)
        self.assertEqual(len(self.box.messages),1)

    def test_last_body_line_can_change_without_conflicting_with_appended_signature(self):
        request,saved=self.existing()
        result=self.service.save_reviewed(self.a,{**request,'body':BODY.replace('Are you the appropriate person to contact about peptide sourcing?',
            'Could you direct me to your sourcing colleague?'),'edit_id':saved['draft_id']})
        self.assertEqual(result['state'],'draft_created',result)
        self.assertIn('Nep\nUtideBio.com',result['data']['body'])

    def test_html_and_plain_mismatch_never_becomes_plaintext_replacement(self):
        request,saved=self.existing()
        message=BytesParser(policy=policy.default).parsebytes(self.box.messages[b'7'])
        message.get_body(preferencelist=('html',)).set_content('<p>Different hidden business.</p>',subtype='html')
        self.box.messages[b'7']=message.as_bytes()
        result=self.service.save_reviewed(self.a,{**request,'edit_id':saved['draft_id']})
        self.assertNotEqual(result['state'],'draft_created')
        self.assertEqual(len(self.box.appended),1)

    def test_more_than_fifty_drafts_is_not_a_partial_unique_selection(self):
        request,saved=self.existing()
        for n in range(8,59):self.box.messages[str(n).encode()]=self.box.messages[b'7']
        result=self.service.save_reviewed(self.a,{**request,'edit_id':saved['draft_id']})
        self.assertEqual(result.get('error_code'),'draft_lookup_limit',result)
        self.assertEqual(len(self.box.appended),1)

    def test_unverifiable_same_subject_candidate_does_not_make_another_one_unique(self):
        request,saved=self.existing()
        other=BytesParser(policy=policy.default).parsebytes(self.box.messages[b'7'])
        other.get_body(preferencelist=('plain',)).set_content('Unverifiable original content')
        self.box.messages[b'8']=other.as_bytes()
        result=self.service.save_reviewed(self.a,{**request,'edit_id':saved['draft_id']})
        self.assertEqual(result.get('error_code'),'draft_recovery_unsupported',result)
        self.assertEqual(len(self.box.appended),1)

    def test_known_html_with_missing_uidvalidity_refuses_confirmation_preview(self):
        request,saved=self.existing()
        first=self.service.save_reviewed(self.a,{**request,'body':BODY.replace('manufacture','supply'),'edit_id':saved['draft_id']})
        self.box.validity=b''
        preview=self.service.handle(self.a,{**request,'body':'Another proposed body','edit_id':first['draft_id']})
        self.assertEqual(preview.get('error_code'),'draft_version_changed',preview)
        self.assertNotIn('confirmation_token',preview)
        self.assertEqual(len(self.box.appended),2)

    def test_changed_after_confirmation_preview_is_refused_before_append(self):
        request,saved=self.existing()
        preview=self.service.handle(self.a,{**request,'body':BODY.replace('manufacture','supply'),'edit_id':saved['draft_id']})
        self.box.messages[b'7']=self.box.messages[b'7']+b'external change'
        result=self.service.confirm(self.a,preview['confirmation_token'])
        self.assertEqual(result['state'],'failed',result)
        self.assertEqual(len(self.box.appended),1)
        self.assertFalse(self.box.deleted)
