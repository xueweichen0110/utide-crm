import io
import os
import unittest
import zipfile
from xml.sax.saxutils import escape

MAIN = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
PKG = 'http://schemas.openxmlformats.org/package/2006/relationships'
CASE = os.path.join('outputs', 'DCAT_ImportYeti_汇总评分_20261116',
                    'DCAT_ImportYeti_公司汇总及最新评级_含联系人_查重标注.xlsx')


def _col(index):
    letters = ''
    while index > 0:
        index, remainder = divmod(index - 1, 26)
        letters = chr(65 + remainder) + letters
    return letters


def build_workbook(sheets):
    """Build a minimal xlsx: sheets=[{name, rows, formulas, links, dates, styles}]."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as archive:
        names = ''.join(
            f'<sheet name="{escape(sheet["name"])}" sheetId="{i}" r:id="rId{i}"/>'
            for i, sheet in enumerate(sheets, 1))
        archive.writestr('xl/workbook.xml', f'<workbook xmlns="{MAIN}" xmlns:r="{REL}">'
                                            f'<sheets>{names}</sheets></workbook>')
        rels = ''.join(f'<Relationship Id="rId{i}" Target="worksheets/sheet{i}.xml"/>'
                       for i in range(1, len(sheets) + 1))
        archive.writestr('xl/_rels/workbook.xml.rels', f'<Relationships xmlns="{PKG}">{rels}</Relationships>')
        styled = any(sheet.get('dates') for sheet in sheets)
        if styled:
            archive.writestr('xl/styles.xml',
                             f'<styleSheet xmlns="{MAIN}"><cellXfs count="2">'
                             '<xf numFmtId="0"/><xf numFmtId="14"/></cellXfs></styleSheet>')
        for number, sheet in enumerate(sheets, 1):
            formulas = sheet.get('formulas') or {}
            links = sheet.get('links') or {}
            dates = sheet.get('dates') or set()
            parts = []
            for row_index, row in enumerate(sheet['rows'], 1):
                cells = []
                for column_index, value in enumerate(row, 1):
                    ref = f'{_col(column_index)}{row_index}'
                    if ref in formulas:
                        formula, cached = formulas[ref]
                        cells.append(f'<c r="{ref}"><f>{escape(str(formula))}</f>'
                                     f'<v>{escape(str(cached))}</v></c>')
                    elif ref in dates:
                        cells.append(f'<c r="{ref}" s="1"><v>{value}</v></c>')
                    elif value is None or value == '':
                        continue
                    else:
                        cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{escape(str(value))}</t></is></c>')
                parts.append(f'<row r="{row_index}">{"".join(cells)}</row>')
            hyperlinks = ''
            if links:
                hyperlinks = '<hyperlinks>' + ''.join(
                    f'<hyperlink ref="{ref}" r:id="rId{i}"/>'
                    for i, ref in enumerate(links, 1)) + '</hyperlinks>'
                link_rels = ''.join(
                    f'<Relationship Id="rId{i}" Target="{escape(url)}" TargetMode="External"/>'
                    for i, url in enumerate(links.values(), 1))
                archive.writestr(f'xl/worksheets/_rels/sheet{number}.xml.rels',
                                 f'<Relationships xmlns="{PKG}">{link_rels}</Relationships>')
            archive.writestr(f'xl/worksheets/sheet{number}.xml',
                             f'<worksheet xmlns="{MAIN}" xmlns:r="{REL}"><sheetData>'
                             f'{"".join(parts)}</sheetData>{hyperlinks}</worksheet>')
    return out.getvalue()


def main_sheet(rows, include_rating=True):
    header = ['公司编号', '公司名称', '邮箱', '联系人']
    if include_rating:
        header.append('最新AI线索评级')
    header.append('未知列')
    return {'name': '主表', 'rows': [['示例名单'], [], header] + rows}


class RosterXlsxTests(unittest.TestCase):
    def analyze(self, sheets, **options):
        from app.mail.roster_xlsx import analyze
        return analyze(build_workbook(sheets), '名单.xlsx', options)

    def test_title_rows_reordered_columns_and_unknown_header_keep_original_position(self):
        result = self.analyze([main_sheet([
            ['C001', ' Acme Ltd ', 'jane@acme.test', 'Jane', 'B', '保留原值'],
            ['C002', 'Beta Bio', '', 'Bob', 'C', '']])])
        row = result['rows'][0]
        self.assertEqual(row['company_name'], 'Acme Ltd')
        self.assertEqual(row['external_code'], 'C001')
        self.assertEqual([item['email'] for item in row['contacts']], ['jane@acme.test'])
        self.assertEqual(row['score_snapshot']['rating'], 'B')
        unknown = [item for item in row['attributes'] if item['column_name'] == '未知列']
        self.assertEqual(unknown[0]['value'], '保留原值')
        self.assertEqual(unknown[0]['column_letter'], 'F')
        self.assertEqual(result['destinations']['unassigned_business_cells'], 0)
        self.assertTrue(result['complete'])

    def test_duplicate_headers_keep_both_values_by_position(self):
        result = self.analyze([{'name': '主表', 'rows': [
            ['公司名称', '邮箱', '邮箱'], ['Acme', 'a@acme.test', 'b@acme.test']]}])
        row = result['rows'][0]
        self.assertEqual([item['email'] for item in row['contacts']], ['a@acme.test'])
        duplicated = [item for item in row['attributes'] if '重复' in item['note']]
        self.assertEqual(duplicated[0]['value'], 'b@acme.test')
        self.assertEqual(duplicated[0]['status'], 'needs_review')
        self.assertEqual(result['validation']['duplicate_headers'][0]['column'], '邮箱')

    def test_oversize_cell_rejects_whole_workbook_and_names_the_cell(self):
        big = 'x' * 33000
        with self.assertRaisesRegex(ValueError, r'主表.*B2.*未导入'):
            self.analyze([{'name': '主表', 'rows': [
                ['公司名称', '备注'], ['Acme', big]]}])

    def test_formula_is_not_executed_and_is_marked_for_review(self):
        result = self.analyze([{
            'name': '主表', 'rows': [['公司名称', '备注'], ['Acme', '']],
            'formulas': {'B2': ('1+1', 2)}}])
        attribute = [item for item in result['rows'][0]['attributes']
                     if item['column_name'] == '备注'][0]
        self.assertEqual(attribute['value'], '2')
        self.assertEqual(attribute['status'], 'needs_review')
        self.assertIn('公式', attribute['note'])
        self.assertTrue(result['review_required'])
        self.assertEqual(result['validation']['formula_total'], 1)

    def test_hyperlink_target_is_preserved_without_fetching_it(self):
        result = self.analyze([{
            'name': '主表', 'rows': [['公司名称', '官网'], ['Acme', '示例']],
            'links': {'B2': 'https://acme.test/about'}}])
        attribute = [item for item in result['rows'][0]['attributes']
                     if item['column_name'] == '官网'][0]
        self.assertEqual(attribute['value'], '示例')
        self.assertEqual(attribute['link'], 'https://acme.test/about')
        self.assertIn('超链接', attribute['note'])

    def test_date_formatted_cell_is_converted_and_original_serial_kept(self):
        result = self.analyze([{
            'name': '主表', 'rows': [['公司名称', '成立日期'], ['Acme', 45000]],
            'dates': {'B2'}}])
        attribute = [item for item in result['rows'][0]['attributes']
                     if item['column_name'] == '成立日期'][0]
        self.assertEqual(attribute['value'], '2023-03-15')
        self.assertEqual(attribute['type'], 'date')

    def test_name_only_detail_is_a_candidate_and_never_attached(self):
        result = self.analyze([
            {'name': '主表', 'rows': [
                ['公司编号', '公司名称', '最新AI线索评级'], ['C1', 'Acme', 'A']]},
            {'name': '联系人回填', 'rows': [
                ['对应主表公司', '姓名', '邮箱（用户提供）'], ['Acme', 'Jane', 'jane@acme.test']]}])
        self.assertEqual(len(result['rows']), 1)
        self.assertEqual(result['rows'][0]['contacts'], [])
        self.assertEqual(result['associations']['name_candidate'], 1)
        candidate = result['candidates'][0]
        self.assertEqual(candidate['contact']['email'], 'jane@acme.test')
        self.assertIn('未自动挂接', candidate['reason'])

    def test_group_pending_contact_is_saved_as_candidate_not_confirmed(self):
        result = self.analyze([
            {'name': '主表', 'rows': [
                ['公司编号', '公司名称', '最新AI线索评级'], ['C1', 'Acme', 'A']]},
            {'name': '联系人回填', 'rows': [
                ['公司编号', '对应主表公司', '主体及回填状态', '姓名', '邮箱（用户提供）'],
                ['C1', 'Acme', '集团主体待核', 'Jane', 'jane@acme.test']]}])
        target = result['rows'][0]
        self.assertEqual(target['contacts'], [])
        self.assertEqual(len(target['candidates']), 1)
        self.assertEqual(target['candidates'][0]['contact']['email'], 'jane@acme.test')
        self.assertTrue(any(item['status'] == 'needs_review'
                            for item in target['attributes']
                            if item['column_name'].startswith('候选联系人')))

    def test_code_linked_contact_is_attached_with_file_scoped_relation(self):
        result = self.analyze([
            {'name': '主表', 'rows': [
                ['公司编号', '公司名称', '最新AI线索评级'], ['C1', 'Acme', 'A']]},
            {'name': '联系人回填', 'rows': [
                ['公司编号', '姓名', '邮箱（用户提供）'], ['C1', 'Jane', 'jane@acme.test']]}])
        self.assertEqual(result['rows'][0]['contacts'][0]['email'], 'jane@acme.test')
        self.assertEqual(result['associations']['code_linked'], 1)
        origin = result['details'][0]['fields']
        self.assertEqual(origin['company_code'], 'C1')

    def test_unknown_business_sheet_requires_mapping_then_resolves(self):
        sheets = [main_sheet([['C1', 'Acme', 'a@acme.test', 'Jane', 'A', '']]),
                  {'name': '神秘表', 'rows': [
                      ['潜在对象', '区域', '备注'], ['甲', '华东', 'x'], ['乙', '华南', 'y'],
                      ['丙', '华北', 'z'], ['丁', '西南', 'w']]}]
        result = self.analyze(sheets)
        self.assertIn('神秘表', result['unknown_sheets'])
        self.assertTrue(result['mapping_needed'])
        self.assertEqual(result['complete'], False)
        resolved = self.analyze(sheets, mapping_hints={'神秘表': {
            'role': 'main', 'header_row': 1,
            'columns': {'A': 'company_name', 'B': 'city', 'C': 'category'}}})
        self.assertFalse(resolved['mapping_needed'])
        self.assertEqual(len(resolved['rows']), 5)
        self.assertEqual(resolved['rows'][1]['company_name'], '甲')

    def test_mapping_hint_unknown_field_is_rejected(self):
        with self.assertRaisesRegex(ValueError, '未知字段'):
            self.analyze([main_sheet([['C1', 'Acme', '', '', 'A', '']])],
                         mapping_hints={'主表': {'header_row': 3,
                                                'columns': {'B': 'not_a_field'}}})

    def test_same_name_rows_require_explicit_policy(self):
        sheets = [main_sheet([['C1', 'Acme', '', '', 'A', ''],
                              ['C2', 'acme', '', '', 'B', '']])]
        result = self.analyze(sheets)
        self.assertTrue(result['conflicts'])
        merged = self.analyze(sheets, same_name_policy='merge')
        self.assertEqual(len(merged['rows']), 2)
        self.assertEqual(merged['rows'][1]['state'], 'skipped')
        self.assertEqual(merged['rows'][0]['score_snapshot']['rating'], 'A')
        held = self.analyze(sheets, same_name_policy='hold')
        self.assertTrue(all(row['state'] == 'failed' for row in held['rows']))

    def test_raw_export_sheet_is_preserved_verbatim_without_guessing_columns(self):
        result = self.analyze([main_sheet([['C1', 'Acme', '', '', 'A', '']]),
                               {'name': '原始记录', 'rows': [
                                   ['原列1', '原列2', '原列3'], ['Company', 'City', 'Total'],
                                   ['Acme', 'Boston', '12']]}])
        raw = [item for item in result['structure'] if item['name'] == '原始记录'][0]
        self.assertEqual(raw['role'], 'raw')
        raw_rows = [row for row in result['details'] if row['sheet'] == '原始记录']
        self.assertEqual(raw_rows[0]['fields'], {})
        self.assertEqual(result['destinations']['unassigned_business_cells'], 0)

    def test_notes_sheet_creates_no_business_object(self):
        result = self.analyze([main_sheet([['C1', 'Acme', '', '', 'A', '']]),
                               {'name': '说明与用量', 'rows': [['说明'], ['本表为示例'], ['请勿据此下单']]}])
        notes = [item for item in result['structure'] if item['name'] == '说明与用量'][0]
        self.assertIn(notes['role'], ('notes', 'stats'))
        self.assertEqual(len(result['rows']), 1)
        self.assertTrue(result['ignored'])

    def test_sample_key_links_evidence_without_creating_extra_objects(self):
        result = self.analyze([
            {'name': '客户资料', 'rows': [
                ['样本ID', '公司名称', '类型线索'], ['H01', 'Acme', 'manufacturer']]},
            {'name': '参考信息', 'rows': [
                ['样本ID', '公司名称', '来源标题', '来源URL', '缓存原文（节选）', '证据状态'],
                ['H01', 'Acme', 'FDA company page', 'https://example.com/a', 'Some quote', '未核实'],
                ['H01', 'Acme', 'Product page', 'https://example.com/b', 'Another quote', '未核实']]}
        ])
        self.assertEqual(len(result['rows']), 1)
        self.assertEqual(result['structure'][1]['role'], 'evidence')
        self.assertEqual(result['associations']['code_linked'], 2)
        self.assertEqual(result['rows'][0]['sources'], [])
        self.assertEqual(result['conflicts'], [])
        self.assertEqual(result['destinations']['unassigned_business_cells'], 0)

    def test_web_source_title_is_not_an_acquisition_source(self):
        from app.mail.roster_xlsx import _header_field
        self.assertEqual(_header_field('来源标题'), 'evidence_title')
        self.assertEqual(_header_field('来源URL'), 'evidence_url')
        self.assertEqual(_header_field('来源渠道'), 'source_name')

    def test_repeated_header_is_preserved_without_creating_an_object(self):
        result = self.analyze([{'name': '名单', 'rows': [
            ['样本ID', '公司名称', '官网'], ['H01', 'Acme', 'https://example.com'],
            ['样本ID', '公司名称', '官网'], ['H02', 'Beta', 'https://example.org']]}])
        self.assertEqual([row['company_name'] for row in result['rows']], ['Acme', 'Beta'])
        self.assertTrue(result['ignored'])

    def test_model_mapping_bounds_preserve_footer_without_keyword_rules(self):
        result = self.analyze([{'name':'任意表', 'rows':[
            ['编号','公司'], ['A','Acme'], ['与业务无关的任意说明','全文保留']]}],
            mapping_hints={'任意表':{'role':'main','header_row':1,
                'data_start_row':2,'data_end_row':2,
                'columns':{'A':'company_code','B':'company_name'}}})
        self.assertEqual(len(result['rows']),1)
        self.assertEqual(result['structure'][0]['data_end_row'],2)
        self.assertTrue(result['ignored'][0]['preserved_cells'])
        with self.assertRaises(ValueError):
            self.analyze([main_sheet([['C1','Acme','','','A','']])],
                mapping_hints={'主表':{'header_row':3,'data_start_row':True}})

    def test_case_workbook_read_only_structure_and_field_destinations(self):
        if not os.path.exists(CASE):
            self.skipTest('案例文件不在当前工作区')
        with open(CASE, 'rb') as handle:
            content = handle.read()
        from app.mail.roster_xlsx import analyze
        result = analyze(content, '案例.xlsx')
        self.assertEqual(len(result['structure']), 9)
        self.assertEqual(len(result['rows']), 256)
        self.assertFalse(result['mapping_needed'])
        self.assertEqual(result['destinations']['unassigned_business_cells'], 0)
        self.assertGreater(result['associations']['code_linked'], 0)
        self.assertGreater(result['associations']['subject_candidates'], 0)
        ratings = [row['score_snapshot'].get('rating') for row in result['rows']]
        self.assertTrue(any(ratings))
        self.assertTrue(any(row['score_snapshot'].get('old_rating') for row in result['rows']))


if __name__ == '__main__':
    unittest.main()
