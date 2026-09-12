import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import zipfile

from app.agent import exhibitors as e
from app.agent.service import LocalAgentService
from scripts.test_local_agent import FakeRepository


def workbook():
    out = io.BytesIO()
    xml = '''<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>
    <row><c r="A1" t="inlineStr"><is><t>company-name</t></is></c><c r="B1" t="inlineStr"><is><t>country</t></is></c></row>
    <row><c r="A2" t="inlineStr"><is><t>Example</t></is></c><c r="B2" t="inlineStr"><is><t>US</t></is></c></row>
    <row><c r="A3" t="inlineStr"><is><t>Example</t></is></c><c r="B3" t="inlineStr"><is><t>US</t></is></c></row>
    <row><c r="A4" t="inlineStr"><is><t>Example R&amp;D</t></is></c></row>
    </sheetData></worksheet>'''
    with zipfile.ZipFile(out,'w') as z: z.writestr('xl/worksheets/sheet1.xml',xml)
    return out.getvalue()


class Search:
    configured = False
    def search(self,*args,**kwargs):
        return [{'url':'https://example.com/contact','title':'Example',
                 'snippet':'Example purchasing: procurement@example.com'}]


rows, count = e.parse_xlsx(workbook())
assert len(rows) == 2 and count == 3
assert rows[1]['company_name'] == 'Example R&D'
with TemporaryDirectory() as d, patch.object(e, 'ROOT', Path(d)):
    uploaded = e.upload('cxw','test.xlsx',workbook())
    assert uploaded['count'] == 2
    assert e.latest_batch('QiGang') is None
    agent = LocalAgentService(FakeRepository(), lambda *a: None, Search())
    result = agent.handle('我给你一个参展商名单，可以帮我先筛优先级然后深挖联系方式吗')
    assert result['type'] == 'error' and '未配置' in result['message']
    result = agent.handle('初筛参展商')
    assert result['type'] == 'confirmation'
    assert agent.pending[result['confirmation_token']].kind == 'exhibitors'
    assert agent.handle('初筛参展商',actor_userid='unknown')['type'] == 'forbidden'
    assert '不写CRM、不发邮件' in result['message']

source = 'https://example.com/contact'
proposed = {'contacts':[
 {'kind':'email','value':'procurement@example.com','source_url':source,
  'evidence':'Example purchasing: procurement@example.com','company_evidence':'Example','name':'','role':''},
 {'kind':'email','value':'ceo@example.com','source_url':source,
  'evidence':'ceo@example.com','company_evidence':'Example'},
 {'kind':'email','value':'procurement@example.com','source_url':'https://invented.com',
  'evidence':'Example purchasing: procurement@example.com','company_evidence':'Example'},
]}
with patch.object(e,'chat_json',return_value=proposed):
    result = e.enrich(None,Search(),{'company_name':'Example'})
    assert len(result['contacts']) == 1
    assert result['contact_status'] == 'pending_review'
print('Exhibitor parsing, dedup, owner isolation, routing, and source validation tests passed.')
