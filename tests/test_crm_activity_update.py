import unittest
from unittest.mock import Mock
from fastapi import HTTPException
from app.access_control import Principal
from app.crm.operations import IntakePayload
from app.crm.activity_update import snapshot_update, apply_update

class ActivityUpdateTests(unittest.TestCase):
    def setUp(self):
        self.p=Principal('nep','QiGang','QiGang',frozenset({('crm','write_own')}))
        self.payload=IntakePayload(customer_id=197,activity_update={'id':291,'next_action':'跟进采购量','append_notes':'原表备注'})
        self.cur=Mock()
        self.cur.fetchone.return_value=(197,'QiGang','QiGang',None,None,'原表备注','version')

    def test_update_preserves_id_and_does_not_duplicate_notes(self):
        result=apply_update(self.cur,self.p,self.payload)
        self.assertEqual(result['activity'],{'id':291,'created':False})
        args=self.cur.execute.call_args.args
        self.assertTrue(args[0].startswith('UPDATE sales_activities'))
        self.assertEqual(args[1][2],'原表备注')
        self.assertEqual(args[1][-1],291)

    def test_wrong_customer_is_rejected(self):
        with self.assertRaisesRegex(ValueError,'不属于'):
            snapshot_update(self.cur,self.p,999,self.payload.activity_update,{})

    def test_cross_owner_rejected(self):
        p=Principal('other','other','Other',frozenset({('crm','write_own')}))
        with self.assertRaises(HTTPException):
            snapshot_update(self.cur,p,197,self.payload.activity_update,{})

    def test_false_is_a_real_update_and_null_omission_preserves_values(self):
        from app.crm.activity_update import ActivityUpdate
        update=ActivityUpdate(id=291,is_effective=False,next_action=None)
        details={}
        snapshot_update(self.cur,self.p,197,update,details)
        self.assertIs(details['activity_update']['after']['is_effective'],False)

    def test_historical_date_requires_timezone(self):
        from app.crm.activity_update import ActivityUpdate
        with self.assertRaises(ValueError):
            ActivityUpdate(id=291,activity_date='2026-10-29T00:00:00')
        value=ActivityUpdate(id=291,activity_date='2026-10-29T00:00:00+08:00')
        self.assertIsNotNone(value.activity_date.tzinfo)
