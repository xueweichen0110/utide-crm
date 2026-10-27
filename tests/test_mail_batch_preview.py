import unittest
from unittest.mock import MagicMock,patch
from app.access_control import Principal

class PreviewTests(unittest.TestCase):
    def test_fuzzy_name_key_normalizes_legal_suffixes_and_common_pharma_spelling(self):
        from app.mail.batch_preview import fuzzy_name
        self.assertEqual(fuzzy_name('ABC Pharmaceutical Ltd.'),fuzzy_name('ABC Pharma'))
        self.assertEqual(fuzzy_name('ＡＢＣ Pharmaceuticals Incorporated'),fuzzy_name('ABC Pharma'))
        self.assertEqual(fuzzy_name('甲乙丙丁有限公司'),fuzzy_name('甲乙丙丁'))
        self.assertEqual(fuzzy_name('ABC Ltd'),'')
        self.assertEqual(fuzzy_name('Pharma Ltd'),'')

    def test_fuzzy_lookup_only_returns_owner_names_and_ignores_unrelated_candidates(self):
        from app.mail.batch_preview import customer_suspicions
        cursor=MagicMock()
        cursor.fetchone.return_value={'snapshot_table':None}
        cursor.fetchall.return_value=[{'row_number':4,'company_name':'ABC Pharmaceutical Ltd','salesperson_name':'张三'},
                                     {'row_number':4,'company_name':'ABC Logistics','salesperson_name':'李四'}]
        p=Principal('a','owner-a','A',frozenset({('crm','read_own')}))
        with patch('app.mail.batch_preview.get_connection') as connect:
            connect.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value=cursor
            result=customer_suspicions(p,[{'row_number':4,'input':{'company_name':'ABC Pharma'}}])
        self.assertEqual(result,{4:['张三']})
        self.assertNotIn('Pharmaceutical',str(result))

    def test_fuzzy_candidates_are_bounded_and_generic_names_do_not_query(self):
        from app.mail.batch_preview import customer_suspicions
        p=Principal('a','owner-a','A',frozenset({('crm','read_own')}))
        with patch('app.mail.batch_preview.get_connection') as connect:
            self.assertEqual(customer_suspicions(p,[{'row_number':4,'input':{'company_name':'Pharma Ltd'}}]),{})
            connect.assert_not_called()
            cursor=connect.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
            cursor.fetchall.return_value=[{'row_number':4,'company_name':'ABC Pharma','salesperson_name':'张三'}]*26
            with self.assertRaisesRegex(ValueError,'候选过多'):
                customer_suspicions(p,[{'row_number':4,'input':{'company_name':'ABC Pharma'}}])

    def test_candidate_prefix_uses_nfkc_lower_and_snapshot_uses_its_casefold_storage(self):
        from app.mail.batch_preview import customer_suspicions
        cursor=MagicMock();cursor.fetchone.return_value={'snapshot_table':None};cursor.fetchall.return_value=[]
        p=Principal('a','owner-a','A',frozenset({('crm','read_own')}))
        with patch('app.mail.batch_preview.get_connection') as connect:
            connect.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value=cursor
            customer_suspicions(p,[{'row_number':4,'input':{'company_name':'ＡＢＣ Pharma'}},
                                  {'row_number':5,'input':{'company_name':'ßABC Pharma'}}])
        query,params=cursor.execute.call_args_list[2].args
        self.assertIn('normalize(c.customer_name,NFKC)',query)
        inputs=params[0].obj
        self.assertEqual(inputs[0]['prefix'],'abc')
        self.assertEqual(inputs[1]['prefix'],'ßab')
        self.assertEqual(inputs[1]['snapshot_prefix'],'ssa')

    def test_suspected_summary_is_distinct_from_confirmed_and_has_no_candidate_details(self):
        from app.mail.batch_preview import summarize
        rows=[{'row_number':4,'input':{'company_name':'甲公司'},'error':''}]
        text=summarize(rows,{},True,suspected={4:['张三']})
        self.assertIn('名称相近',text)
        self.assertIn('请与他核实是否为同一家公司',text)
        self.assertNotIn('已存在',text)
        confirmed=summarize(rows,{4:['李四']},True,suspected={4:['张三']})
        self.assertNotIn('名称相近',confirmed)
        self.assertIn('核查暂未完成',summarize(rows,{},True,fuzzy_checked=False))

    def test_plain_summary_has_no_normal_rows_or_internal_metadata(self):
        from app.mail.batch_preview import summarize
        rows=[{'row_number':4,'input':{'company_name':'正常公司','email':'private@example.test'},'state':'ready','error':''}]
        self.assertEqual(summarize(rows,{},True),'读取到1条客户记录，请继续发送处理要求。')

    def test_named_anomalies_and_customer_owner_only(self):
        from app.mail.batch_preview import summarize
        rows=[{'row_number':4,'input':{'company_name':'甲公司'},'error':'缺少邮箱，请补充。'},
              {'row_number':5,'input':{'company_name':'乙公司'},'error':'与甲公司邮箱重复，请核实。'},
              {'row_number':6,'input':{'company_name':'丙公司','email':'private@example.test'},'error':''}]
        text=summarize(rows,{6:['张三']},True)
        for value in ['读取到3条客户记录','甲公司','缺少邮箱','与甲公司邮箱重复','跟进销售为张三','具体事宜可与他核实','请继续发送处理要求']: self.assertIn(value,text)
        self.assertNotIn('private@example.test',text)
        self.assertNotIn('第6行',text)
        self.assertIn('暂未完成',summarize(rows,{},False))

    def test_crm_queries_only_return_input_row_and_owner_without_broad_read_access(self):
        from app.mail.batch_preview import customer_conflicts
        p=Principal('a','owner-a','A',frozenset({('crm','read_own')}))
        cursor=MagicMock()
        cursor.fetchone.return_value={'snapshot_table':None}
        cursor.fetchall.return_value=[{'row_number':4,'salesperson_name':'张三'}]
        with patch('app.mail.batch_preview.get_connection') as connect:
            connect.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value=cursor
            result=customer_conflicts(p,[{'row_number':4,'input':{'company_name':'Acme','email':'a@example.test'}}])
        self.assertEqual(result,{4:['张三']})
        queries='\n'.join(c.args[0] for c in cursor.execute.call_args_list)
        self.assertIn('salesperson_name',queries)
        self.assertNotIn('SELECT *',queries)
        self.assertNotIn('ILIKE',queries)
        unauthorized=Principal('b','owner-b','B',frozenset())
        with self.assertRaises(Exception): customer_conflicts(unauthorized,[])

    def test_customer_lowercase_key_and_snapshot_nfkc_key_match_their_storage_rules(self):
        from app.mail.batch_preview import customer_conflicts
        cursor=MagicMock()
        cursor.fetchall.return_value=[]
        cursor.fetchone.return_value={'snapshot_table':None}
        p=Principal('a','owner-a','A',frozenset({('crm','read_own')}))
        with patch('app.mail.batch_preview.get_connection') as connect:
            connect.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value=cursor
            customer_conflicts(p,[{'row_number':4,'input':{'company_name':'Straße GmbH','email':''}},
                                  {'row_number':5,'input':{'company_name':'Ａｃｍｅ＆Ｃｏ','email':''}}])
        inputs=cursor.execute.call_args_list[2].args[1][0].obj
        self.assertEqual(inputs[0]['name_key'],'straße gmbh')
        self.assertEqual(inputs[1]['snapshot_key'],'acmeco')

if __name__=='__main__': unittest.main()
