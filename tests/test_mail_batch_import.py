import unittest
from unittest.mock import patch

from fastapi import HTTPException

from app.access_control import Principal
from app.mail.batch import BatchService
from app.mail.pilot import PilotService
from tests.test_mail_batch import CONFIG, FakeStore, FakeMailbox, Inline, MemoryBatches
from tests.test_mail_batch_xlsx import workbook

XLSX=workbook([['company','email'],['Acme','client@example.test'],['Beta','b@example.test']])
TWO_SHEETS=workbook([['company','email'],['Acme','client@example.test']],sheets=2)


class MemoryFiles:
    def __init__(self):
        self.items={}
    def put(self,actor,file_id,content,file_type='xlsx',filename='list.xlsx',expired=False):
        self.items[str(file_id)]=(actor,content,file_type,filename,expired)
    def read_source(self,actor,file_id):
        item=self.items.get(str(file_id))
        if not item or item[0]!=actor:raise HTTPException(404,'未找到本人附件')
        if item[4]:raise HTTPException(410,'附件已过期，请重新上传')
        return dict(file_id=str(file_id),filename=item[3],file_type=item[2],state='uploaded'),item[1]


class ImportFileTests(unittest.TestCase):
    def setUp(self):
        self.env=patch.dict('os.environ',{'UTIDE_MAIL_ACCOUNTS_JSON':CONFIG,'UTIDE_MAIL_PILOT_USERS':'pilot-a,pilot-b'})
        self.env.start(); self.addCleanup(self.env.stop)
        self.p=Principal('pilot-a','crm-a','A',frozenset({('crm','read_own'),('crm','write_own'),
            ('mail:a@example.test','read_own'),('mail:a@example.test','write_own')}))
        self.other=Principal('pilot-b','crm-b','B',frozenset({('mail:b@example.test','read_own'),('mail:b@example.test','write_own')}))
        self.store=MemoryBatches(); self.box=FakeMailbox()
        self.pilot=PilotService(FakeStore(),lambda uid:self.p,lambda uid:(self.box,'Drafts'),lambda uid:'Signature')
        self.files=MemoryFiles()
        self.generator=lambda row:dict(subject='Samples',body='Hello',facts_version='facts-v1')
        self.service=BatchService(self.store,self.pilot,None,self.generator,lambda uid:'binding-v1',Inline(),
            customer_lookup=lambda p,rows:{},suspect_lookup=lambda p,rows:{},files=self.files)
        self.files.put('pilot-a','11111111-1111-1111-1111-111111111111',XLSX)

    def import_file(self,file_id='11111111-1111-1111-1111-111111111111',**extra):
        return self.service.handle(self.p,dict(action='import_file',file_id=file_id,**extra))

    def test_import_uses_original_bytes_and_returns_real_batch(self):
        result=self.import_file()
        self.assertEqual(result['batch_id'],'1')
        self.assertEqual(result['source_file_id'],'11111111-1111-1111-1111-111111111111')
        self.assertEqual(result['source_filename'],'list.xlsx')
        self.assertFalse(result['reused'])
        self.assertEqual(len(self.store.batches['1']['items']),2)
        self.assertEqual(self.store.batches['1']['state'],'preview')
        self.assertEqual(self.box.appended,[])
        self.assertEqual(self.files.items['11111111-1111-1111-1111-111111111111'][1],XLSX)

    def test_repeat_import_reuses_batch_without_resetting_rows(self):
        bid=self.import_file()['batch_id']
        self.service.handle(self.p,dict(action='generate',batch_id=bid,item_ids=[1,2]))
        versions=[r['version'] for r in self.store.batches[bid]['items']]
        state=self.store.batches[bid]['state']
        result=self.import_file()
        self.assertEqual(result['batch_id'],bid)
        self.assertTrue(result['reused'])
        self.assertIn('未重置行版本',result['message'])
        self.assertEqual([r['version'] for r in self.store.batches[bid]['items']],versions)
        self.assertEqual(self.store.batches[bid]['state'],state)

    def test_cross_user_file_is_rejected_with_owner_message(self):
        self.files.put('pilot-b','22222222-2222-2222-2222-222222222222',XLSX)
        with self.assertRaises(ValueError) as ctx:self.import_file('22222222-2222-2222-2222-222222222222')
        self.assertIn('文件不属于本人',str(ctx.exception))

    def test_expired_file_is_rejected_with_retention_message(self):
        self.files.put('pilot-a','33333333-3333-3333-3333-333333333333',XLSX,expired=True)
        with self.assertRaises(ValueError) as ctx:self.import_file('33333333-3333-3333-3333-333333333333')
        self.assertIn('超过保留期限',str(ctx.exception))

    def test_non_xlsx_file_names_supported_format(self):
        self.files.put('pilot-a','44444444-4444-4444-4444-444444444444',b'%PDF-1.4',file_type='pdf',filename='terms.pdf')
        with self.assertRaises(ValueError) as ctx:self.import_file('44444444-4444-4444-4444-444444444444')
        message=str(ctx.exception)
        self.assertIn('只支持 XLSX',message)
        self.assertIn('terms.pdf',message)

    def test_multi_sheet_requires_explicit_sheet(self):
        self.files.put('pilot-a','55555555-5555-5555-5555-555555555555',TWO_SHEETS)
        with self.assertRaises(ValueError) as ctx:self.import_file('55555555-5555-5555-5555-555555555555')
        self.assertIn('请指定工作表',str(ctx.exception))
        result=self.import_file('55555555-5555-5555-5555-555555555555',sheet='Sheet1')
        self.assertEqual(len(self.store.batches[result['batch_id']]['items']),1)

    def test_import_rejects_unrelated_fields(self):
        # api.py converts pydantic ValidationError into a generic actionable message.
        with self.assertRaises(ValueError):self.import_file(body='should not be here')

    def test_other_actions_still_require_batch_id(self):
        with self.assertRaises(ValueError) as ctx:self.service.handle(self.p,dict(action='status'))
        self.assertIn('请指定批次编号',str(ctx.exception))

    def test_filename_label_is_not_accepted_as_batch_id(self):
        from app.mail.batch_store import BatchStore
        with self.assertRaises(HTTPException) as ctx:BatchStore().get('pilot-a','a@example.test','ZZTEST-1106')
        self.assertEqual(ctx.exception.status_code,400)
        message=ctx.exception.detail
        self.assertIn('必须是系统返回的 UUID',message)
        self.assertIn('ZZTEST-1106',message)
        self.assertIn('import_file',message)


    def test_same_file_different_sheet_is_not_reused(self):
        fid='66666666-6666-6666-6666-666666666666'
        self.files.put('pilot-a',fid,TWO_SHEETS)
        first=self.import_file(fid,sheet='Sheet1')
        second=self.import_file(fid,sheet='Sheet2')
        self.assertNotEqual(first['batch_id'],second['batch_id'])
        self.assertFalse(second['reused'])
        self.assertEqual(len(self.store.batches[second['batch_id']]['items']),1)

    def test_ready_row_accepts_edit_without_generate(self):
        bid=self.import_file()['batch_id']
        row=self.store.batches[bid]['items'][0]
        version=row['version']
        self.assertEqual(row['state'],'ready')
        result=self.service.handle(self.p,dict(action='edit',batch_id=bid,item_id=row['id'],
            version=version,subject='Quotation RM-1',body='Hello, please share the specification.'))
        self.assertEqual(result['type'],'result')
        edited=self.store.batches[bid]['items'][0]
        self.assertEqual(edited['state'],'suggested')
        self.assertEqual(edited['version'],version+1)
        self.assertEqual(edited['body'],'Hello, please share the specification.')

    def test_ready_row_rejects_stale_version(self):
        bid=self.import_file()['batch_id']
        row=self.store.batches[bid]['items'][0]
        with self.assertRaises(ValueError):self.service.handle(self.p,dict(action='edit',batch_id=bid,
            item_id=row['id'],version=row['version']+1,subject='S',body='B'))
        self.assertEqual(self.store.batches[bid]['items'][0]['state'],'ready')


if __name__=='__main__':
    unittest.main()
