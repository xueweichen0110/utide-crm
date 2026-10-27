import copy
from email import policy
from email.parser import BytesParser
from html import escape
import uuid
import unittest
from unittest.mock import patch,MagicMock
from fastapi import HTTPException

from tests import test_mail_batch as batch_tests
from tests import test_mail_pilot as pilot_tests
from tests.test_draft_recovery import Mailbox,BODY


def memory_links(actions,actor,mailbox,roots):
    result={}
    for root in roots:
        root=str(root)
        records=[r for r in actions.values() if r['actor_userid']==actor and r['mailbox']==mailbox]
        first=next((r for r in records if str(r['id'])==root),None)
        if not first:continue
        pending=[(first,0,{root})];leaves=[]
        while pending:
            row,depth,path=pending.pop()
            children=[r for r in records if str(r['payload'].get('edit_id',''))==str(row['id']) and
                (r['state'] in ('draft_created','creating','outcome_unknown') or
                 (r['state']=='cancelled' and r.get('result')=='replaced')) and str(r['id']) not in path]
            if not children or depth>=32:leaves.append((row,depth))
            else:pending.extend((r,depth+1,path|{str(r['id'])}) for r in children)
        if len(leaves)!=1 or leaves[0][1]>=32:
            result[root]={'id':None,'state':'ambiguous','depth':0,'payload':{}}
        else:
            row,depth=leaves[0]
            result[root]={'id':str(row['id']),'state':row['state'],'depth':depth,'payload':copy.deepcopy(row['payload'])}
    return result


class BatchDraftLinkTests(unittest.TestCase):
    def setUp(self):
        self.fixture=batch_tests.BatchTests();self.fixture.setUp();self.addCleanup(self.fixture.doCleanups)
        self.service=self.fixture.service;self.box=Mailbox()
        self.service.pilot.connector=lambda _actor:(self.box,'Drafts')
        self.mailstore=self.fixture.mailstore
        self.mailstore.draft_links=lambda actor,mailbox,roots:memory_links(self.mailstore.actions,actor,mailbox,roots)
        self.service.store.link_saved=self.link_saved

    def link_saved(self,actor,mailbox,bid,iid,version,old_id,new_id,subject,body,steps):
        self.service.store.get(actor,mailbox,bid)
        row=next(r for r in self.service.store.batches[bid]['items'] if r['id']==iid)
        if row['version']!=version or row['action_id']!=old_id:raise ValueError('stale pointer')
        row.update(action_id=new_id,subject=subject,body=body,version=version+steps+1,state='draft_created',error='')

    def saved(self):
        bid=self.fixture.upload_generate()
        # Save the generated item through the existing batch workflow.
        review=self.fixture.review(bid);self.service.confirm(self.fixture.p,review['confirmation_token'])
        row=self.service.store.batches[bid]['items'][0]
        return bid,row

    def status(self,bid):return self.service.handle(self.fixture.p,{'action':'status','batch_id':bid})

    def edit(self,bid,version,body,grant=None,revision=None):
        data={'action':'edit','batch_id':bid,'item_id':1,'version':version,'subject':'Samples','body':body}
        if revision:data['revision']=revision
        return self.service.handle(self.fixture.p,data,grant=grant or {'intent':'save'})

    def test_status_exposes_saved_draft_and_edit_reuses_single_core(self):
        bid,row=self.saved();old=row['action_id']
        item=self.status(bid)['items'][0]
        self.assertEqual(item['draft_id'],old)
        self.assertEqual(item['draft_state'],'draft_created')
        result=self.edit(bid,item['version'],'Updated text')
        self.assertEqual(result['state'],'draft_created',result)
        self.assertNotEqual(row['action_id'],old)
        self.assertEqual(row['action_id'],result['draft_id'])
        self.assertEqual(row['body'],'Updated text')
        self.assertEqual(row['version'],2)
        self.assertEqual(len(self.box.messages),1)

    def test_two_edits_use_latest_id_and_reject_stale_version(self):
        bid,row=self.saved()
        self.assertEqual(self.edit(bid,1,'First change')['state'],'draft_created')
        with self.assertRaises(ValueError):self.edit(bid,1,'Stale content')
        self.assertEqual(self.edit(bid,2,'Second change')['state'],'draft_created')
        self.assertEqual(row['version'],3)
        self.assertEqual(len(self.box.messages),1)

    def test_direct_single_edit_is_visible_without_batch_pointer_hook(self):
        bid,row=self.saved();old=row['action_id']
        result=self.service.pilot.save_reviewed(self.fixture.p,{'action':'draft','edit_id':old,
            'to':'client@example.test','subject':'Samples','body':'Changed through single entry'})
        self.assertEqual(result['state'],'draft_created')
        self.assertEqual(row['action_id'],old)
        item=self.status(bid)['items'][0]
        self.assertEqual(item['draft_id'],result['draft_id'])
        self.assertEqual(item['version'],2)
        self.assertEqual(item['body'],'Changed through single entry')
        self.assertEqual(self.edit(bid,2,'Continue from batch')['state'],'draft_created')
        self.assertEqual(row['version'],3)

    def test_link_write_failure_reports_saved_and_status_recovers_without_append(self):
        bid,row=self.saved()
        with patch.object(self.service.store,'link_saved',side_effect=RuntimeError('database unavailable')):
            result=self.edit(bid,1,'Saved despite pointer failure')
        self.assertEqual(result['state'],'draft_created',result)
        self.assertTrue(result['batch_link_pending'])
        count=len(self.box.appended)
        item=self.status(bid)['items'][0]
        self.assertEqual(item['draft_id'],result['draft_id'])
        self.assertEqual(item['version'],2)
        self.assertEqual(len(self.box.appended),count)
        self.assertEqual(self.edit(bid,2,'Next valid change')['state'],'draft_created')

    def test_no_save_and_confirmation_do_not_lose_batch_link(self):
        bid,row=self.saved();old=row['action_id']
        preview=self.edit(bid,1,'Preview only',grant={'intent':'no_save'})
        self.assertEqual(preview['state'],'preview_only')
        self.assertEqual(row['action_id'],old)
        self.assertEqual(len(self.box.appended),1)
        result=self.service.handle(self.fixture.p,{'action':'edit','batch_id':bid,'item_id':1,
            'version':1,'subject':'Samples','body':'Confirmed change'})
        self.assertEqual(result['type'],'confirmation')
        self.service.pilot.confirm(self.fixture.p,result['confirmation_token'])
        self.assertEqual(self.status(bid)['items'][0]['version'],2)

    def test_unknown_or_ambiguous_successor_and_other_actor_cannot_edit(self):
        bid,row=self.saved()
        record=next(r for r in self.mailstore.actions.values() if r['id']==row['action_id'])
        record['state']='outcome_unknown'
        with self.assertRaises(ValueError):self.edit(bid,1,'Must not write')
        self.assertEqual(len(self.box.appended),1)
        other=pilot_tests.Principal('pilot-b','crm-b','B',frozenset({('mail:b@example.test','write_own'),('mail:b@example.test','read_own')}))
        with self.assertRaises(HTTPException) as caught:self.service.handle(other,{'action':'status','batch_id':bid})
        self.assertEqual(caught.exception.status_code,404)

    def test_saved_batch_edit_keeps_manual_html_signature(self):
        self.service.generator=lambda _row:dict(subject='Samples',body=BODY,facts_version='test')
        bid,row=self.saved()
        message=BytesParser(policy=policy.default).parsebytes(self.box.messages[b'7'])
        del message['X-Utide-Draft-ID'];message.replace_header('Message-ID','<client-rewritten@example.test>')
        message.set_content(BODY+'\n\nNep\nUtideBio.com')
        signature='<div style="color:blue">Nep<br><a href="https://utidebio.com">UtideBio.com</a></div>'
        message.add_alternative(''.join('<p>'+escape(line)+'</p>' for line in BODY.splitlines() if line)+signature,subtype='html')
        self.box.messages[b'7']=message.as_bytes()
        result=self.edit(bid,1,BODY.replace('manufacture','supply'))
        self.assertEqual(result['state'],'draft_created',result)
        self.assertIn('Nep\nUtideBio.com',row['body'])
        html=BytesParser(policy=policy.default).parsebytes(self.box.appended[-1]).get_body(preferencelist=('html',)).get_content()
        self.assertIn(signature,html)

    def test_editing_first_saved_item_leaves_second_item_untouched(self):
        bid=self.service.upload(self.fixture.p,'two.xlsx',batch_tests.workbook([
            ['company','email'],['One','one@example.test'],['Two','two@example.test']]))['batch_id']
        self.service.handle(self.fixture.p,dict(action='generate',batch_id=bid,item_ids=[1,2]))
        preview=self.service.handle(self.fixture.p,dict(action='review',batch_id=bid,items=[{'id':1,'version':1},{'id':2,'version':1}]))
        self.service.confirm(self.fixture.p,preview['confirmation_token'])
        second=copy.deepcopy(self.service.store.batches[bid]['items'][1])
        result=self.edit(bid,1,'First company revised')
        self.assertEqual(result['state'],'draft_created',result)
        self.assertEqual(self.service.store.batches[bid]['items'][1],second)
        self.assertEqual(len(self.box.messages),2)

    def test_unknown_append_result_retains_old_pointer_and_blocks_retries(self):
        bid,row=self.saved();old=row['action_id']
        def uncertain():raise TimeoutError('synthetic unknown result')
        self.box.after_append=uncertain
        result=self.edit(bid,1,'Cannot claim success')
        self.assertEqual(result['state'],'outcome_unknown',result)
        self.assertEqual(row['action_id'],old)
        self.assertEqual(self.status(bid)['items'][0]['draft_state'],'outcome_unknown')
        count=len(self.box.appended)
        with self.assertRaises(ValueError):self.edit(bid,2,'Do not retry')
        self.assertEqual(len(self.box.appended),count)

    def test_branching_successors_are_not_selected_by_time(self):
        bid,row=self.saved();old=row['action_id']
        original=next(r for r in self.mailstore.actions.values() if r['id']==old)
        for n in range(2):
            self.mailstore.actions['branch-'+str(n)]={**copy.deepcopy(original),'id':str(uuid.uuid4()),
                'payload':{**original['payload'],'edit_id':old},'state':'draft_created'}
        item=self.status(bid)['items'][0]
        self.assertIsNone(item['draft_id']);self.assertEqual(item['draft_state'],'ambiguous')
        with self.assertRaises(ValueError):self.edit(bid,1,'Must not choose newest')
        self.assertEqual(len(self.box.appended),1)

    @patch('app.mail.draft_merge.bridge_key',return_value=b'synthetic')
    def test_conflict_can_continue_via_same_batch_edit_revision(self,_key):
        bid,row=self.saved()
        self.box.messages[b'7']=self.box.messages[b'7'].replace(b'Hello',b'Manual wording')
        grant={'intent':'save','session':'s','jti':'one'}
        conflict=self.edit(bid,1,'AI wording',grant=grant)
        self.assertEqual(conflict.get('error_code'),'draft_merge_conflict',conflict)
        result=self.edit(bid,1,'Chosen wording',grant={**grant,'jti':'two'},revision=conflict['revision'])
        self.assertEqual(result['state'],'draft_created',result)
        self.assertEqual(row['version'],2)


class BatchDraftLinkStoreTests(unittest.TestCase):
    def test_lineage_query_is_single_owner_scoped_query_and_ambiguous_is_closed(self):
        from app.mail.store import MailStore
        cursor=MagicMock()
        cursor.fetchall.return_value=[{'root_id':'root','id':'one','state':'draft_created','depth':1,'payload':{}},
            {'root_id':'root','id':'two','state':'outcome_unknown','depth':1,'payload':{}}]
        with patch('app.mail.store.get_connection') as connect:
            connect.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value=cursor
            result=MailStore().draft_links('actor','own@example.test',['root'])
        self.assertEqual(result['root']['state'],'ambiguous')
        cursor.execute.assert_called_once()
        query,params=cursor.execute.call_args.args
        self.assertEqual(params,(['root'],'actor','own@example.test','actor','own@example.test'))
        self.assertNotIn('ORDER BY',query)

    def test_link_saved_requires_owner_version_original_pointer_and_saved_action(self):
        from app.mail.batch_store import BatchStore
        connection=MagicMock();connection.execute.return_value.fetchone.return_value=None
        with patch('app.mail.batch_store.get_connection') as connect:
            connect.return_value.__enter__.return_value=connection
            with self.assertRaises(ValueError):
                BatchStore().link_saved('actor','own@example.test','batch',1,2,'old','new','Subject','Body',3)
        query,params=connection.execute.call_args.args
        for text in ('i.version=%s','i.action_id=%s','a.actor_userid=b.actor_userid','a.mailbox=b.mailbox',"a.state='draft_created'"):
            self.assertIn(text,query)
        self.assertEqual(params,('new','Subject','Body',4,'batch','actor','own@example.test',1,2,'old','new'))
