import unittest
from datetime import date,datetime,timezone
from app.sync_engine import build_wecom_values
from app.mappings.sales_activities import SALES_ACTIVITY_FIELD_MAP,SALES_ACTIVITY_FIELD_TYPES

class TextDates(unittest.TestCase):
 def test_shanghai_date_and_followup_text(self):
  record={'activity_date':datetime(2026,10,28,16,tzinfo=timezone.utc),'next_followup_date':date(2026,11,3)}
  result=build_wecom_values(record,SALES_ACTIVITY_FIELD_MAP,SALES_ACTIVITY_FIELD_TYPES)
  self.assertEqual(result['f7G1Ru'],[{'type':'text','text':'2026-10-29'}])
  self.assertEqual(result['f9k7v4'],[{'type':'text','text':'2026-11-03'}])
 def test_missing_timezone_rejected(self):
  with self.assertRaises(ValueError):
   build_wecom_values({'activity_date':datetime(2026,10,29)}, {'activity_date':'x'}, {'activity_date':'text_date'})
