"""Synthetic-only pilot tests: never connect to a mailbox or production database."""
import importlib.util
import json
import unittest
import hashlib
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from unittest.mock import patch, MagicMock

from app.access_control import Principal
from app.mail import accounts as mail_accounts

CONFIG = json.dumps({'pilot-a': {'address': 'a@example.test', 'password_env': 'PILOT_A_PASSWORD'},
                     'pilot-b': {'address': 'b@example.test', 'password_env': 'PILOT_B_PASSWORD'}})


class PilotConfigurationTests(unittest.TestCase):
    def test_configured_user_has_own_mailbox_and_no_other_credentials(self):
        env = {'UTIDE_MAIL_ACCOUNTS_JSON': CONFIG, 'PILOT_A_PASSWORD': 'only-a',
               'PILOT_B_PASSWORD': 'only-b', 'WECOM_MAIL_APP_PASSWORD': 'default-secret'}
        result = mail_accounts.mail_environment('pilot-a', env)
        self.assertEqual(result['WECOM_MAIL_USERNAME'], 'a@example.test')
        self.assertEqual(result['WECOM_MAIL_APP_PASSWORD'], 'only-a')
        self.assertNotIn('only-b', result.values())
        self.assertNotIn('default-secret', result.values())

    def test_missing_personal_password_does_not_fall_back(self):
        with self.assertRaises(ValueError):
            mail_accounts.mail_environment('pilot-a', {'UTIDE_MAIL_ACCOUNTS_JSON': CONFIG,
                                                       'WECOM_MAIL_APP_PASSWORD': 'default'})

    def test_own_mail_grant_is_enough(self):
        p = Principal('pilot-a', 'crm-a', 'A', frozenset({('mail:a@example.test', 'read_own')}))
        with patch.dict('os.environ', {'UTIDE_MAIL_ACCOUNTS_JSON': CONFIG}):
            self.assertEqual(mail_accounts.authorize_mail('pilot-a', 'read', p), 'a@example.test')

    def test_pilot_service_exists(self):
        self.assertIsNotNone(importlib.util.find_spec('app.mail.pilot'))

    def test_binding_does_not_queue_legacy_history_and_closes_invitation_store(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from app.mail import setup as mail_setup
        env={'UTIDE_MAIL_ACCOUNTS_JSON':CONFIG,'UTIDE_MAIL_PILOT_USERS':'pilot-a,pilot-b',
             'MAIL_SETUP_PUBLIC_URL':'https://setup.example.test'}
        with TemporaryDirectory() as d, patch.dict('os.environ',env), \
             patch.object(mail_setup,'PRIVATE',Path(d)/'store'), \
             patch.object(mail_setup,'authorized'), patch.object(mail_setup.imaplib,'IMAP4_SSL'), \
             patch('app.access_control.load_principal'), patch('app.mail.accounts.authorize_mail'), \
             patch('app.mail.store.MailStore') as store:
            token=mail_setup.issue('pilot-a').split('#')[1]
            mail_setup.save_account(token,'synthetic-secret','Sales A',365)
            store.return_value.request_sync.assert_not_called()
            self.assertEqual(mail_setup.saved_account('pilot-a')['signature'],'Sales A')
            self.assertEqual(mail_setup.signature_pair('pilot-a'),('Sales A',None))
            with self.assertRaises(ValueError): mail_setup.token_actor(token)

    def test_binding_does_not_depend_on_sync_database(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from app.mail import setup as mail_setup
        env={'UTIDE_MAIL_ACCOUNTS_JSON':CONFIG,'UTIDE_MAIL_PILOT_USERS':'pilot-a,pilot-b',
             'MAIL_SETUP_PUBLIC_URL':'https://setup.example.test'}
        with TemporaryDirectory() as d, patch.dict('os.environ',env), \
             patch.object(mail_setup,'PRIVATE',Path(d)/'store'), \
             patch.object(mail_setup,'authorized'), patch.object(mail_setup.imaplib,'IMAP4_SSL'), \
             patch('app.access_control.load_principal'), patch('app.mail.accounts.authorize_mail'), \
             patch('app.mail.store.MailStore') as store:
            store.return_value.request_sync.side_effect=RuntimeError('synthetic database failure')
            token=mail_setup.issue('pilot-a').split('#')[1]
            result=mail_setup.save_account(token,'synthetic-secret','Sales A',90)
            self.assertEqual(result['sync_status'],'not_requested')
            store.return_value.request_sync.assert_not_called()
            self.assertIn('已保存',result['message'])
            self.assertEqual(mail_setup.saved_account('pilot-a')['signature'],'Sales A')
            self.assertEqual(mail_setup.signature_pair('pilot-a'),('Sales A',None))


class FakeStore:
    def __init__(self):
        self.actions = {}
        self.target = {'kind': 'lead', 'id': 1, 'owner': 'pilot-a', 'addresses': ['client@example.test'],
                       'blocked': False, 'contacted': False, 'company_name': 'Synthetic Alpha'}

    def target_snapshot(self, p, kind, target_id):
        from fastapi import HTTPException
        if self.target['owner'] != p.userid:
            raise HTTPException(404)
        return dict(self.target)

    def propose(self, row):
        for old in self.actions.values():
            if old['dedupe_hash'] == row['dedupe_hash']:
                return dict(old), False
        self.actions[row['token_hash']] = row
        return dict(row), True

    def action(self, p, mailbox, digest):
        r = self.actions.get(digest)
        return dict(r) if r and r['actor_userid'] == p.userid and r['mailbox'] == mailbox else None

    def claim(self, p, mailbox, digest):
        r = self.action(p, mailbox, digest)
        if not r or r['state'] != 'pending' or r['expires_at'] <= datetime.now(timezone.utc):
            return False
        self.actions[digest]['state'] = 'creating'
        return True

    def finish(self, p, mailbox, digest, state, result):
        self.actions[digest].update(state=state, result=result)

    def receipt_diagnostics(self, p, mailbox, digest):
        states = {}
        for row in self.actions.values():
            if row['actor_userid'] == p.userid and row['mailbox'] == mailbox:
                states[row['state']] = states.get(row['state'], 0) + 1
        match = next((row for row in self.actions.values() if row['token_hash'] == digest), None)
        return {'own_states': states,
            'live_pending_rows': sum(1 for row in self.actions.values()
                if row['actor_userid'] == p.userid and row['state'] == 'pending'
                and row['expires_at'] > datetime.now(timezone.utc)),
            'hash_matches_any_row': bool(match),
            'hash_matches_own_mailbox': bool(match and match['actor_userid'] == p.userid and match['mailbox'] == mailbox),
            'matched_state': match['state'] if match else None,
            'matched_expired': bool(match['expires_at'] <= datetime.now(timezone.utc)) if match else None}

    def draft(self, p, mailbox, action_id):
        from fastapi import HTTPException
        for r in self.actions.values():
            if r['id'] == action_id and r['actor_userid'] == p.userid and r['mailbox'] == mailbox:
                return dict(r)
        raise HTTPException(404)

    def mark_replaced(self, p, mailbox, action_id):
        for r in self.actions.values():
            if r['id'] == action_id:r.update(state='cancelled',result='replaced')

    def draft_links(self,actor,mailbox,roots):
        # Legacy fixtures only query the original batch action; successor scenarios use a dedicated graph fake.
        return {str(root):dict(id=str(row['id']),state=row['state'],depth=0,payload=row['payload'])
            for root in roots for row in self.actions.values()
            if str(row['id'])==str(root) and row['actor_userid']==actor and row['mailbox']==mailbox}

    def cancel_pending(self, p, mailbox, action_id):
        for r in self.actions.values():
            if r['id'] == action_id and r['actor_userid'] == p.userid and r['mailbox'] == mailbox and r['state']=='pending':
                r['state']='cancelled'
                return True
        return False


class FakeMailbox:
    def __init__(self):
        self.appended = []
        self.fail = False
        self.capabilities = (b'IMAP4rev1', b'UIDPLUS')
        self.source = b''
        self.commands = []

    def append(self, folder, flags, date, raw):
        self.appended.append(raw)
        if self.fail:
            raise TimeoutError('must not disclose credentials')
        return 'OK', [b'created']

    def logout(self): pass

    def select(self, *args, **kwargs): return 'OK', [b'1']

    def uid(self, command, *args):
        self.commands.append((command,args))
        if command == 'SEARCH': return 'OK', [b'7']
        if command == 'FETCH': return 'OK', [(b'7',self.source)]
        return 'OK', [b'done']


@unittest.skipUnless(importlib.util.find_spec('app.mail.pilot'), 'implementation not yet present')
class PilotWorkflowTests(unittest.TestCase):
    def setUp(self):
        from app.mail.pilot import PilotService
        self.env = patch.dict('os.environ', {'UTIDE_MAIL_ACCOUNTS_JSON': CONFIG,
                                            'UTIDE_MAIL_PILOT_USERS': 'pilot-a,pilot-b'})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.a = Principal('pilot-a', 'crm-a', 'A', frozenset({('mail:a@example.test', 'read_own'),
            ('mail:a@example.test', 'write_own'), ('ai_crm', 'read_own'), ('ai_crm', 'write_own')}))
        self.b = Principal('pilot-b', 'crm-b', 'B', frozenset({('mail:b@example.test', 'read_own'),
            ('mail:b@example.test', 'write_own'), ('ai_crm', 'read_own')}))
        self.store, self.box = FakeStore(), FakeMailbox()
        self.current = self.a
        self.service = PilotService(self.store, lambda uid: self.current,
                                    lambda uid: (self.box, 'Drafts'), lambda uid: 'Signed A')
        self.request = dict(action='draft', target_kind='lead', target_id=1,
                            to='client@example.test', subject='Samples', body='Proposed text')

    def test_own_grants_preview_exact_content_and_confirm_after_restart(self):
        from app.mail.pilot import PilotService
        preview = self.service.handle(self.a, self.request)
        self.assertIn('Proposed text', preview['message'])
        self.assertNotIn('Signed A', preview['message'])
        self.assertEqual(self.box.appended, [])
        restarted = PilotService(self.store, lambda uid: self.a,
                                 lambda uid: (self.box, 'Drafts'), lambda uid: 'Changed signature')
        done = restarted.confirm(self.a, preview['confirmation_token'])
        self.assertEqual(done['state'], 'draft_created')
        self.assertEqual(len(self.box.appended), 1)
        self.assertNotIn(b'Signed A', self.box.appended[0])
        restarted.confirm(self.a, preview['confirmation_token'])
        self.assertEqual(len(self.box.appended), 1)

    def test_cross_user_and_changed_target_cannot_confirm(self):
        from fastapi import HTTPException
        preview = self.service.handle(self.a, self.request)
        with self.assertRaises(HTTPException):
            self.service.confirm(self.b, preview['confirmation_token'])
        self.store.target['blocked'] = True
        with self.assertRaises((ValueError, HTTPException)):
            self.service.confirm(self.a, preview['confirmation_token'])
        self.assertEqual(self.box.appended, [])

    def test_revocation_checked_before_external_write(self):
        from fastapi import HTTPException
        preview = self.service.handle(self.a, self.request)
        self.current = Principal('pilot-a', 'crm-a', 'A', frozenset())
        with self.assertRaises(HTTPException):
            self.service.confirm(self.a, preview['confirmation_token'])
        self.assertEqual(self.box.appended, [])

    def test_unknown_append_is_not_retried_or_reported_sent(self):
        preview = self.service.handle(self.a, self.request)
        self.box.fail = True
        result = self.service.confirm(self.a, preview['confirmation_token'])
        self.assertEqual(result['state'], 'outcome_unknown')
        self.service.confirm(self.a, preview['confirmation_token'])
        self.assertEqual(len(self.box.appended), 1)

    def test_expired_duplicate_and_header_injection(self):
        preview = self.service.handle(self.a, self.request)
        self.assertNotIn('confirmation_token', self.service.handle(self.a, self.request))
        digest = hashlib.sha256(preview['confirmation_token'].encode()).hexdigest()
        self.store.actions[digest]['expires_at'] = datetime.now(timezone.utc) - timedelta(seconds=1)
        with self.assertRaises(ValueError):
            self.service.confirm(self.a, preview['confirmation_token'])
        with self.assertRaises(ValueError):
            self.service.handle(self.a, {**self.request, 'subject': 'Hi\r\nBcc: other@example.test'})

    def test_no_arbitrary_recipient_or_hidden_identity(self):
        with self.assertRaises(ValueError):
            self.service.handle(self.a, {**self.request, 'to': 'other@example.test'})
        with self.assertRaises(ValueError):
            self.service.handle(self.a, {**self.request, 'actor': 'pilot-b'})

    def test_chat_edit_replaces_only_exact_unchanged_draft(self):
        old = self.service.handle(self.a, self.request)
        self.service.confirm(self.a, old['confirmation_token'])
        self.box.source = self.box.appended[0]
        new = self.service.handle(self.a, {**self.request,'body':'Revised in chat','edit_id':old['draft_id']})
        self.assertIn('Revised in chat',new['message'])
        self.assertEqual(len(self.box.appended),1)
        result = self.service.confirm(self.a,new['confirmation_token'])
        self.assertEqual(result['state'],'draft_created')
        self.assertEqual(len(self.box.appended),2)
        self.assertIn(('EXPUNGE',(b'7',)),self.box.commands)
        self.assertTrue(all('UNDELETED' in args for command,args in self.box.commands if command=='SEARCH'))

    def test_ambiguous_draft_returns_precise_conflict_without_appending(self):
        old=self.service.handle(self.a,self.request)
        self.service.confirm(self.a,old['confirmation_token'])
        self.box.source=self.box.appended[0]
        original_uid=self.box.uid
        self.box.uid=lambda command,*args: ('OK',[b'7 8']) if command=='SEARCH' else original_uid(command,*args)
        edit=self.service.handle(self.a,{**self.request,'body':'Revision','edit_id':old['draft_id']})
        result=self.service.confirm(self.a,edit['confirmation_token'])
        self.assertEqual(result['state'],'failed')
        self.assertEqual(result['error_code'],'draft_ambiguous')
        self.assertEqual(result['matching_drafts'],2)
        self.assertFalse(result['allow_create_fallback'])
        self.assertFalse(result['retryable'])
        self.assertEqual(len(self.box.appended),1)
        self.assertFalse(any(c[0]=='STORE' for c in self.box.commands))

    def test_transport_headers_and_mime_encoding_do_not_block_unchanged_draft(self):
        from email import policy
        from email.parser import BytesParser
        for mode in ('transport_header','quoted_printable'):
            with self.subTest(mode=mode):
                self.setUp()
                old=self.service.handle(self.a,self.request)
                self.service.confirm(self.a,old['confirmation_token'])
                raw=self.box.appended[0]
                if mode=='transport_header':
                    raw=b'Received: by mailbox\r\n'+raw.replace(b'\n',b'\r\n')
                else:
                    parsed=BytesParser(policy=policy.default).parsebytes(raw)
                    parsed.set_content(parsed.get_content(),cte='quoted-printable')
                    raw=parsed.as_bytes()
                self.box.source=raw
                edit=self.service.handle(self.a,{**self.request,'body':'Revised','edit_id':old['draft_id']})
                result=self.service.confirm(self.a,edit['confirmation_token'])
                self.assertEqual(result['state'],'draft_created')
                self.assertEqual(len(self.box.appended),2)

    def test_semantic_fallback_still_rejects_changed_identity_or_content(self):
        from email import policy
        from email.parser import BytesParser
        changes={'Subject':'Human subject','To':'other@example.test','From':'other@example.test',
                 'Message-ID':'<other@example.test>','X-Utide-Draft-ID':'other',
                 'Cc':'other@example.test','Bcc':'other@example.test','Reply-To':'other@example.test',
                 'In-Reply-To':'<other@example.test>','References':'<other@example.test>'}
        for header,value in changes.items():
            with self.subTest(header=header):
                self.setUp()
                old=self.service.handle(self.a,self.request)
                self.service.confirm(self.a,old['confirmation_token'])
                message=BytesParser(policy=policy.default).parsebytes(self.box.appended[0])
                if header in message:message.replace_header(header,value)
                else:message[header]=value
                self.box.source=message.as_bytes()
                edit=self.service.handle(self.a,{**self.request,'body':'Revision','edit_id':old['draft_id']})
                result=self.service.confirm(self.a,edit['confirmation_token'])
                self.assertEqual(result.get('error_code'),
                                 'draft_not_found' if header=='X-Utide-Draft-ID' else 'draft_content_changed')
                self.assertEqual(len(self.box.appended),1)

    def test_semantic_fallback_rejects_added_attachment_or_html(self):
        from email import policy
        from email.parser import BytesParser
        for mode in ('attachment','html'):
            with self.subTest(mode=mode):
                self.setUp()
                old=self.service.handle(self.a,self.request)
                self.service.confirm(self.a,old['confirmation_token'])
                message=BytesParser(policy=policy.default).parsebytes(self.box.appended[0])
                if mode=='attachment':message.add_attachment(b'file',maintype='application',subtype='octet-stream',filename='file.bin')
                else:message.add_alternative('<p>changed</p>',subtype='html')
                self.box.source=message.as_bytes()
                edit=self.service.handle(self.a,{**self.request,'body':'Revision','edit_id':old['draft_id']})
                self.assertEqual(self.service.confirm(self.a,edit['confirmation_token']).get('error_code'),'draft_content_changed')
                self.assertEqual(len(self.box.appended),1)

    def test_semantic_fallback_rejects_duplicate_headers_and_invalid_charset(self):
        from app.mail.pilot import same_draft_content,build_message
        old={'mailbox':'a@example.test','id':'sample','payload':self.request}
        raw=build_message(old['mailbox'],old['id'],self.request).as_bytes()
        self.assertFalse(same_draft_content(b'Subject: Samples\n'+raw,old))
        self.assertFalse(same_draft_content(b'Content-Type: text/plain\n'+raw,old))
        self.assertFalse(same_draft_content(raw.replace(b'charset="utf-8"',b'charset="unknown-charset"'),old))

    def test_manual_mailbox_edit_is_not_overwritten(self):
        old = self.service.handle(self.a,self.request)
        self.service.confirm(self.a,old['confirmation_token'])
        self.box.source = self.box.appended[0].replace(b'Proposed text',b'Human modification')
        new = self.service.handle(self.a,{**self.request,'body':'Another proposal','edit_id':old['draft_id']})
        self.assertEqual(self.service.confirm(self.a,new['confirmation_token'])['state'],'failed')
        self.assertEqual(len(self.box.appended),1)
        self.assertFalse(any(c[0]=='STORE' for c in self.box.commands))

    def test_without_uidplus_chat_edit_refuses_external_write(self):
        old = self.service.handle(self.a,self.request)
        self.service.confirm(self.a,old['confirmation_token'])
        self.box.capabilities = (b'IMAP4rev1',)
        new = self.service.handle(self.a,{**self.request,'body':'Revised','edit_id':old['draft_id']})
        self.assertEqual(self.service.confirm(self.a,new['confirmation_token'])['state'],'failed')
        self.assertEqual(len(self.box.appended),1)

    def test_cancel_pending_version_prevents_old_confirmation(self):
        old=self.service.handle(self.a,self.request)
        result=self.service.handle(self.a,{'action':'cancel','edit_id':old['draft_id']})
        self.assertIn('已取消',result['message'])
        self.assertEqual(self.service.confirm(self.a,old['confirmation_token'])['state'],'cancelled')
        self.assertEqual(len(self.box.appended),0)

    def test_draft_folder_is_quoted_for_imap_append(self):
        self.service.connector = lambda uid: (self.box, 'Draft Messages')
        preview = self.service.handle(self.a, self.request)
        with patch.object(self.box, 'append', wraps=self.box.append) as append:
            self.service.confirm(self.a, preview['confirmation_token'])
            self.assertEqual(append.call_args.args[0], '"Draft Messages"')


@unittest.skipUnless(importlib.util.find_spec('app.mail.sync'), 'implementation not yet present')
class MailParsingTests(unittest.TestCase):
    def test_thread_match_is_unique_and_rechecks_current_owner(self):
        from app.mail.store import MailStore
        p=Principal('pilot-a','crm-a','A',frozenset())
        conn=MagicMock()
        cur=conn.cursor.return_value.__enter__.return_value
        cur.fetchall.return_value=[{'lead_id':1,'customer_id':None}]
        cur.fetchone.return_value=None  # No new sales-lead or conversion mapping.
        store=MailStore()
        with patch.object(store,'message_visible',return_value=True):
            self.assertEqual(store.match_thread(conn,p,'a@example.test',['old@example.test']),('lead',1))
        self.assertEqual(cur.execute.call_args_list[0].args[1],('pilot-a','a@example.test',['old@example.test']))
        with patch.object(store,'message_visible',return_value=False):
            self.assertEqual(store.match_thread(conn,p,'a@example.test',['old@example.test']),(None,None))
        cur.fetchall.return_value=[{'lead_id':1,'customer_id':None},{'lead_id':2,'customer_id':None}]
        with patch.object(store,'message_visible',return_value=True):
            self.assertEqual(store.match_thread(conn,p,'a@example.test',['old@example.test']),(None,None))

    def test_delivery_notice_keeps_headers_without_automatic_crm_link_or_event(self):
        from app.mail.sync import persist_batch
        conn,store=MagicMock(),MagicMock()
        store.match_thread.return_value=('lead',1)
        p=Principal('pilot-a','crm-a','A',frozenset({('ai_crm','write_own')}))
        row=dict(uid=1,message_id='notice@example.test',logical_key='notice',sender='mailer-daemon@example.test',
                 recipients=['a@example.test'],subject='Delivery status',body='Failed',refs=['old@example.test'],
                 occurred_at=datetime.now(timezone.utc),event_kind='failure_notice')
        persist_batch(conn,p,'a@example.test',dict(folder='INBOX',backfill=True),[row],1,1,True,False,store)
        store.match.assert_not_called()
        store.match_thread.assert_not_called()
        inserts=conn.cursor.return_value.__enter__.return_value.execute.call_args_list
        self.assertIn('INSERT INTO customer_email_interactions',inserts[0].args[0])
        self.assertEqual(inserts[0].args[1][7],'inbound')
        self.assertEqual(inserts[0].args[1][9],['a@example.test'])
        self.assertEqual(inserts[0].args[1][13],row['occurred_at'])
        self.assertIsNone(inserts[0].args[1][14])
        self.assertIsNone(inserts[0].args[1][17])
        self.assertFalse(any('outreach_email_events' in call.args[0] for call in inserts))
        self.assertEqual(inserts[0].args[1][15],'failure_notice')

    def test_sent_without_message_id_keeps_array_recipients_and_send_time(self):
        from app.mail.sync import persist_batch
        conn,store=MagicMock(),MagicMock()
        store.match.return_value=(None,None)
        p=Principal('pilot-a','crm-a','A',frozenset())
        now=datetime.now(timezone.utc)
        row=dict(uid=8,message_id=None,logical_key='no-mid',sender='a@example.test',
                 recipients=['one@example.test','two@example.test'],subject='Edited',body='Final manual text',
                 refs=[],occurred_at=now,event_kind='reply_unreviewed')
        persist_batch(conn,p,'a@example.test',dict(folder='Sent Messages',backfill=True),[row],1,8,True,False,store)
        insert=conn.cursor.return_value.__enter__.return_value.execute.call_args_list[0]
        params=insert.args[1]
        self.assertIsNone(params[5])
        self.assertEqual(params[7],'outbound')
        self.assertEqual(params[9],row['recipients'])
        self.assertEqual(params[11],'Final manual text')
        self.assertIsNone(params[13])
        self.assertEqual(params[14],now)
        self.assertEqual(params[15],'sent')
        self.assertEqual(params[-1].obj,{'mail_classification':'needs_review',
                                       'filter_reason':'legacy','body_omitted':False})
        self.assertFalse(any('outreach_email_events' in call.args[0]
                             for call in conn.cursor.return_value.__enter__.return_value.execute.call_args_list))

    def test_modified_sent_body_and_missing_message_id_are_preserved(self):
        from app.mail.sync import parse_message
        m = EmailMessage()
        m['From'] = 'a@example.test'
        m['To'] = 'client@example.test'
        m['Date'] = 'Thu, 15 Oct 2026 08:00:00 +0000'
        m['Subject'] = 'Actually sent'
        m.set_content('Sales edited this in the mailbox')
        row = parse_message(m.as_bytes(), datetime.now(timezone.utc))
        self.assertIn('Sales edited', row['body'])
        self.assertIsNone(row['message_id'])
        self.assertEqual(row['subject'], 'Actually sent')

    def test_html_is_plain_text_and_message_id_case_preserved(self):
        from app.mail.sync import parse_message
        m=EmailMessage();m['Message-ID']='<AbC@example.test>'
        m['References']='<old@example.test>'
        m.set_content('<p>Hello</p><script>steal()</script><img src="https://tracker">',subtype='html')
        row=parse_message(m.as_bytes(),datetime.now(timezone.utc))
        self.assertEqual(row['message_id'],'AbC@example.test')
        self.assertIn('Hello',row['body']); self.assertNotIn('steal',row['body'])
        self.assertNotIn('tracker',row['body'])

    def test_uid_incremental_bound_and_reset(self):
        from app.mail.sync import fetch_batch
        class Box:
            def select(self, folder, readonly):
                assert readonly is True
                return 'OK',[]
            def response(self,key): return key,[b'2']
            def uid(self,cmd,*args):
                if cmd=='SEARCH': return 'OK',[b'1 2 3']
                if args[-1]=='(RFC822.SIZE INTERNALDATE)':
                    return 'OK',[b'1 (RFC822.SIZE 100 INTERNALDATE "15-Oct-2026 00:00:00 +0000")']
                assert 'PEEK' in args[-1]
                return 'OK',[(b'1',b'From: c@example.test\r\nTo: a@example.test\r\n\r\nFinal body')]
        cp=dict(uidvalidity=2,last_uid=2,since_date=None)
        rows,v,last,done,reset=fetch_batch(Box(),'INBOX',cp)
        self.assertEqual([r['uid'] for r in rows],[3]);self.assertEqual(last,3)
        rows,v,last,done,reset=fetch_batch(Box(),'INBOX',{**cp,'uidvalidity':1},limit=2)
        self.assertEqual([r['uid'] for r in rows],[1,2]);self.assertTrue(reset);self.assertFalse(done)

    def test_failed_fetch_does_not_return_advanced_checkpoint(self):
        from app.mail.sync import fetch_batch
        class Box:
            def select(self,*a,**k): return 'OK',[]
            def response(self,key): return key,[b'1']
            def uid(self,cmd,*args): return ('OK',[b'1']) if cmd=='SEARCH' else ('NO',[])
        with self.assertRaises(ValueError):
            fetch_batch(Box(),'INBOX',dict(uidvalidity=1,last_uid=0,since_date=None))


if __name__ == '__main__':
    unittest.main()
