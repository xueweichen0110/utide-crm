import unittest
from unittest.mock import patch
from tests import test_mail_crm_projection as fixtures
from app.mail.crm_projection import project,WeComMailSink


class WorkbenchSinkTests(unittest.TestCase):
    def sink(self,extra=None):
        sink=WeComMailSink.__new__(WeComMailSink)
        sink.layout='workbench21';sink.owners={'a':'Sales A'};sink.labels={'a':'Sales A'}
        sink.body_limit=2000;sink.advice_limit=4000;sink.version_limit=200
        sink.extra_fields=extra or {}
        sink.options={'mail_type':['待判断'],'delivery_status':['待确认']}
        return sink

    def test_values_and_readback_share_same_contract(self):
        row=fixtures.ProjectionTests().row();row['contact_id']=12;row['crm_activity_id']=21
        value=project(row,'utide_test');sink=self.sink();cells=sink.values(value)
        self.assertEqual(cells['fmH4ne'],value['record_no'])
        self.assertEqual(cells['fCZyJZ'],'12')
        self.assertEqual(cells['frAkCO'],'21')
        self.assertTrue(sink.verify({'values':cells},value))
        cells['f6aNwU']='changed'
        self.assertFalse(sink.verify({'values':cells},value))

    def test_long_body_rejected_instead_of_truncated(self):
        value=project(fixtures.ProjectionTests().row(),'utide_test');value['body']='x'*2001
        with self.assertRaisesRegex(ValueError,'cell_limit'):self.sink().values(value)

    def test_missing_select_option_prevents_write(self):
        value=project(fixtures.ProjectionTests().row(),'utide_test');sink=self.sink();sink.options={}
        with self.assertRaises(ValueError):sink.values(value)

    def test_advice_columns_are_written_only_after_field_ids_are_verified(self):
        value=project(fixtures.ProjectionTests().row(),'utide_test')
        value.update(development_advice='【已有依据】x',score_result_version='SR-20261117-abc')
        extra={'development_advice':'fDEV1','score_result_version':'fVER1'}
        cells=self.sink(extra).values(value)
        self.assertEqual(cells['fDEV1'],'【已有依据】x');self.assertEqual(cells['fVER1'],'SR-20261117-abc')
        plain=self.sink().values(value)
        self.assertNotIn('fDEV1',plain);self.assertNotIn('fVER1',plain)

    def test_unconfigured_advice_keeps_original_21_columns(self):
        value=project(fixtures.ProjectionTests().row(),'utide_test')
        value['development_advice']='【已有依据】x'
        cells=self.sink().values(value)
        self.assertEqual(cells['fmH4ne'],value['record_no'])
        self.assertNotIn('fDEV1',cells);self.assertNotIn('fVER1',cells)

    def test_oversize_advice_is_rejected_not_truncated(self):
        value=project(fixtures.ProjectionTests().row(),'utide_test')
        value['development_advice']='x'*4001
        with self.assertRaisesRegex(ValueError,'不截断'):
            self.sink({'development_advice':'fDEV1','score_result_version':'fVER1'}).values(value)
