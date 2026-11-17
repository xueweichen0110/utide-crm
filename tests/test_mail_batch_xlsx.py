import io
import unittest
import zipfile
from xml.sax.saxutils import escape


def workbook(rows, sheets=1, formula=False):
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as z:
        z.writestr('xl/workbook.xml', '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>' + ''.join(f'<sheet name="Sheet{i}" sheetId="{i}" r:id="rId{i}"/>' for i in range(1, sheets+1)) + '</sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels', '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' + ''.join(f'<Relationship Id="rId{i}" Target="worksheets/sheet{i}.xml"/>' for i in range(1,sheets+1)) + '</Relationships>')
        cells = ''.join('<row r="%s">%s</row>' % (n, ''.join(f'<c r="{chr(65+i)}{n}" t="inlineStr">' + ('<f>1+1</f>' if formula and n == 2 and i == 0 else '') + f'<is><t>{escape(str(v))}</t></is></c>' for i,v in enumerate(row))) for n,row in enumerate(rows,1))
        for i in range(1,sheets+1):
            z.writestr(f'xl/worksheets/sheet{i}.xml', '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'+cells+'</sheetData></worksheet>')
    return out.getvalue()


class XlsxTests(unittest.TestCase):
    def test_common_export_headers_are_not_tied_to_our_template(self):
        result=self.parse([['Company Name','Contact Person','Email Address','Website URL'],
            ['Olympia Pharmacy','Jane Smith','jane@example.test','https://example.test']])
        self.assertEqual(result['rows'][0]['input']['company_name'],'Olympia Pharmacy')
        self.assertEqual(result['rows'][0]['input']['contact_name'],'Jane Smith')
        self.assertEqual(result['rows'][0]['input']['email'],'jane@example.test')

    def test_explicit_mapping_handles_unknown_headers_and_preserves_cell_provenance(self):
        from app.mail.batch_xlsx import parse_batch_xlsx
        result=parse_batch_xlsx(workbook([['潜在合作方','对接人员','工作地址'],
            ['Olympia Pharmacy','Jane Smith','jane@example.test']]),'custom.xlsx',
            mapping={'company_name':'A','contact_name':'B','email':'C'},header_row=1)
        row=result['rows'][0]
        self.assertEqual(row['input']['email'],'jane@example.test')
        self.assertEqual(row['input']['source_cells']['email']['cell'],'C2')
        self.assertEqual(result['import_mapping']['header_row'],1)

    def test_no_header_mapping_is_explicit_and_duplicate_column_mapping_is_rejected(self):
        from app.mail.batch_xlsx import parse_batch_xlsx
        content=workbook([['Olympia Pharmacy','jane@example.test']])
        result=parse_batch_xlsx(content,'custom.xlsx',mapping={'company_name':'A','email':'B'},header_row=0)
        self.assertEqual(result['rows'][0]['row_number'],1)
        with self.assertRaises(ValueError):
            parse_batch_xlsx(content,'custom.xlsx',mapping={'company_name':'A','email':'A'},header_row=0)

    def test_unknown_headers_offer_real_workbook_structure_instead_of_guessing_fields(self):
        from app.mail.batch_xlsx import inspect_workbook
        result=inspect_workbook(workbook([['合作单位','业务对接','联系地址'],['Olympia','Jane','jane@example.test']]),'custom.xlsx')
        self.assertEqual(result['sheets'][0]['name'],'Sheet1')
        self.assertEqual(result['rows'][1]['cells']['B'],'Jane')

    def test_title_rows_and_blank_padded_template_find_the_actual_header(self):
        result=self.parse([[],['一、客户基础信息'],['客户编号','公司名称','邮箱','联系人'],[1,'甲公司','a@example.test','甲'],[2,'乙公司','','乙']])
        self.assertEqual(len(result['rows']),2)
        self.assertEqual(result['rows'][0]['row_number'],4)
        self.assertIn('邮箱待补充',result['rows'][1]['error'])
        self.assertEqual(result['rows'][1]['state'],'ready')

    def test_named_duplicate_and_conflict_messages_not_just_row_numbers(self):
        result=self.parse([['公司名称','邮箱'],['甲公司','a@example.test'],['乙公司','A@example.test']])
        self.assertIn('乙公司',result['rows'][0]['error'])
        self.assertIn('甲公司',result['rows'][1]['error'])

    def test_distinguishes_missing_duplicate_and_ambiguous_headers(self):
        for rows,reason in [([['说明'],['联系人'],['甲']], '未找到'),
                            ([['公司名称','邮箱','电子邮箱']], '重复'),
                            ([['公司名称','邮箱'],['公司名称','邮箱']], '多处')]:
            with self.assertRaisesRegex(ValueError,reason): self.parse(rows)
        rows=[['说明']]*20+[['公司名称','邮箱'],['甲','a@example.test']]
        with self.assertRaisesRegex(ValueError,'前20行'): self.parse(rows)

    def parse(self, rows, **kwargs):
        from app.mail.batch_xlsx import parse_batch_xlsx
        return parse_batch_xlsx(workbook(rows, **kwargs), '名单.xlsx')

    def test_preview_normalizes_and_retains_source(self):
        result = self.parse([['公司名称','邮箱','联系人','业务需求'], [' Acme ', ' A@EXAMPLE.COM ', 'Li', 'Peptides']])
        row = result['rows'][0]
        self.assertEqual(row['input']['email'], 'a@example.com')
        self.assertEqual(row['state'], 'ready')
        self.assertIn('名单.xlsx', row['input']['source'])
        self.assertEqual(row['row_number'], 2)

    def test_invalid_duplicate_and_conflicting_subject(self):
        result = self.parse([['company','email'], ['Acme','a@example.com'], ['Acme','A@example.com'], ['Other','a@example.com'], ['Bad','no'], ['', 'b@example.com']])
        self.assertEqual([r['state'] for r in result['rows']], ['needs_review','duplicate','needs_review','invalid','invalid'])

    def test_required_headers_formula_and_limits(self):
        for rows,kwargs in [([['联系人'],['A']],{}), ([['company','email'],['A','a@example.com']],{'formula':True}), ([['company','email']]+[['A',f'a{i}@example.com'] for i in range(101)],{})]:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError): self.parse(rows,**kwargs)
        self.assertEqual(len(self.parse([['company','email']]+[['A',f'a{i}@example.com'] for i in range(100)])['rows']),100)

    def test_company_only_rows_can_be_researched_without_fabricated_email(self):
        for rows in ([['公司名称'],['EcoPharmPlus']],
                     [['公司名称','邮箱','联系人'],['EcoPharmPlus','','Sohrab Khan']]):
            row=self.parse(rows)['rows'][0]
            self.assertEqual(row['state'],'ready')
            self.assertEqual(row['input']['email'],'')
            self.assertIn('待补充',row['error'])
        row=self.parse([['company','email'],['Acme','wrong-address']])['rows'][0]
        self.assertEqual(row['state'],'invalid')

    def test_multiple_sheets_require_selection(self):
        from app.mail.batch_xlsx import parse_batch_xlsx
        content=workbook([['company','email'],['A','a@example.com']],sheets=2)
        with self.assertRaises(ValueError): parse_batch_xlsx(content,'a.xlsx')
        self.assertEqual(parse_batch_xlsx(content,'a.xlsx','Sheet2')['sheet'],'Sheet2')

    def test_zip_limit_and_external_entities(self):
        from app.mail.batch_xlsx import parse_batch_xlsx
        with self.assertRaises(ValueError): parse_batch_xlsx(b'x'*(8*1024*1024+1),'a.xlsx')
        with self.assertRaises(ValueError): parse_batch_xlsx(b'not zip','a.xlsx')

    def test_delivered_template_has_supported_headers_and_accepts_contacts(self):
        from pathlib import Path
        from app.mail.batch_xlsx import parse_batch_xlsx
        path=Path(__file__).resolve().parents[1]/'materials/mail-batch/邮件名单模板.xlsx'
        with zipfile.ZipFile(path) as source:
            out=io.BytesIO()
            with zipfile.ZipFile(out,'w') as target:
                for name in source.namelist():
                    data=source.read(name)
                    if name=='xl/worksheets/sheet1.xml':
                        root=__import__('xml.etree.ElementTree',fromlist=['ElementTree']).fromstring(data)
                        ns='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
                        container=root.find(ns+'sheetData')
                        import xml.etree.ElementTree as ET
                        row=ET.SubElement(container,ns+'row',{'r':'20'})
                        for ref,value in [('A20','Synthetic Company'),('B20','buyer@example.test')]:
                            cell=ET.SubElement(row,ns+'c',{'r':ref,'t':'inlineStr'})
                            ET.SubElement(ET.SubElement(cell,ns+'is'),ns+'t').text=value
                        data=ET.tostring(root)
                    target.writestr(name,data)
        result=parse_batch_xlsx(out.getvalue(),path.name)
        self.assertEqual(result['rows'][0]['state'],'ready')
