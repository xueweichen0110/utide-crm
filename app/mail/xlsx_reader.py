"""Bounded, read-only OOXML workbook reader shared by the mail importers.

The reader never executes formulas, macros or external links and never writes
anything. Workbook text is untrusted data, not an instruction.

Limits are explicit: exceeding any of them rejects the whole workbook with the
offending sheet/cell instead of truncating and later claiming a complete import.
"""
from __future__ import annotations

import io
import posixpath
import re
import zipfile
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta

NS = {'m': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
REL_NS = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
PKG_REL_NS = 'http://schemas.openxmlformats.org/package/2006/relationships'

DEFAULT_LIMITS = {
    'max_bytes': 8 * 1024 * 1024,
    'max_uncompressed': 64 * 1024 * 1024,
    'max_entries': 2000,
    'max_sheets': 50,
    'max_rows': 20000,
    'max_cells': 300000,
    'max_cell_chars': 32767,
}
BUILTIN_DATE_FORMATS = frozenset(
    list(range(14, 23)) + list(range(27, 37)) + list(range(45, 48)) + list(range(50, 59)))
DATE_TOKEN = re.compile(r'[ymdhs]', re.I)
CELL_REF = re.compile(r'([A-Z]{1,3})([1-9][0-9]*)')


def column_letters(index):
    letters = ''
    while index > 0:
        index, remainder = divmod(index - 1, 26)
        letters = chr(65 + remainder) + letters
    return letters


def column_index(reference):
    letters = re.sub(r'\d', '', reference or '')
    if not re.fullmatch(r'[A-Z]{1,3}', letters):
        raise ValueError('单元格坐标无效，无法确认原始位置')
    index = 0
    for char in letters:
        index = index * 26 + (ord(char) - 64)
    return index


def _reject_entity(xml_bytes):
    upper = xml_bytes.upper()
    if b'<!DOCTYPE' in upper or b'<!ENTITY' in upper:
        raise ValueError('不支持含外部实体的工作簿；请另存为标准 xlsx 后重试')


def _text_of(node):
    return ''.join(item.text or '' for item in node.findall('.//m:t', NS))


def _shared_strings(archive, names):
    if 'xl/sharedStrings.xml' not in names:
        return []
    data = archive.read('xl/sharedStrings.xml')
    _reject_entity(data)
    root = ET.fromstring(data)
    return [_text_of(item) for item in root.findall('m:si', NS)]


def _date_styles(archive, names):
    """Return cellXfs indexes whose number format is a date/time format."""
    if 'xl/styles.xml' not in names:
        return set()
    data = archive.read('xl/styles.xml')
    _reject_entity(data)
    root = ET.fromstring(data)
    custom = set()
    for item in root.findall('m:numFmts/m:numFmt', NS):
        code = str(item.get('formatCode') or '')
        stripped = re.sub(r'"[^"]*"|\[[^\]]*\]|\\.', '', code)
        if DATE_TOKEN.search(stripped):
            custom.add(int(item.get('numFmtId') or -1))
    result = set()
    for index, item in enumerate(root.findall('m:cellXfs/m:xf', NS)):
        number = int(item.get('numFmtId') or 0)
        if number in BUILTIN_DATE_FORMATS or number in custom:
            result.add(index)
    return result


def _iso_date(serial, date1904=False):
    value = float(serial)
    base = datetime(1904, 1, 1) if date1904 else datetime(1899, 12, 30)
    moment = base + timedelta(days=value)
    if moment.hour == moment.minute == moment.second == 0:
        return moment.strftime('%Y-%m-%d')
    return moment.strftime('%Y-%m-%d %H:%M:%S')


def _cell_value(cell, shared, date_styles, date1904):
    kind = cell.get('t') or 'n'
    raw = cell.findtext('m:v', '', NS)
    if kind == 's':
        try:
            return str(shared[int(raw)] or '').replace('\r\n', '\n').strip(), 'string', ''
        except (ValueError, IndexError):
            return '', 'error', ''
    if kind == 'inlineStr':
        return _text_of(cell).replace('\r\n', '\n').strip(), 'string', ''
    if kind == 'b':
        return ('是' if raw == '1' else '否'), 'boolean', ''
    if kind == 'e':
        return '', 'error', ''
    text = str(raw or '').strip()
    style = cell.get('s')
    if text and style is not None and str(style).isdigit() and int(style) in date_styles:
        try:
            return _iso_date(text, date1904), 'date', text
        except (ValueError, OverflowError):
            return text, 'number', ''
    if re.fullmatch(r'-?\d+\.0+', text):
        text = text.split('.')[0]
    return text, 'number', ''


def read_workbook(content, filename, *, allow_formulas=True, keep_hyperlinks=True,
                  collect_media=True, max_bytes=None, max_uncompressed=None,
                  max_entries=None, max_sheets=None, max_rows=None, max_cells=None,
                  max_cell_chars=None):
    """Parse an xlsx workbook into positional rows.

    Returns ``{'sheets': [{'name','rows': [(row_number, {column_index: cell})]}],
    'media': [...], 'formula_cells': [...], 'hyperlink_cells': [...]}``.
    Each cell is ``{'column','value','formula','hyperlink','type','serial'}``.
    """
    limits = dict(DEFAULT_LIMITS)
    for key, value in {'max_bytes': max_bytes, 'max_uncompressed': max_uncompressed,
                       'max_entries': max_entries, 'max_sheets': max_sheets,
                       'max_rows': max_rows, 'max_cells': max_cells,
                       'max_cell_chars': max_cell_chars}.items():
        if value is not None:
            limits[key] = value
    name = str(filename or '')
    if not name.lower().endswith('.xlsx'):
        raise ValueError('仅支持 .xlsx 工作簿；.xls/.xlsm 请另存为 .xlsx（系统不执行宏）')
    if not isinstance(content, bytes) or not content or len(content) > limits['max_bytes']:
        raise ValueError(f'请使用 {limits["max_bytes"] // (1024 * 1024)}MB 以内的 xlsx 文件')
    formula_cells, hyperlink_cells = [], []
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            entries = archive.infolist()
            names = [item.filename for item in entries]
            if len(entries) > limits['max_entries'] or len(set(names)) != len(names):
                raise ValueError('工作簿条目超过限制或存在重复条目')
            if sum(item.file_size for item in entries) > limits['max_uncompressed']:
                raise ValueError('工作簿解压后超过限制，请拆分后再上传')
            if any(item.startswith('xl/vbaProject') for item in names):
                raise ValueError('文件包含宏；系统不执行宏，请另存为不含宏的 .xlsx 后上传')

            def xml(path):
                data = archive.read(path)
                _reject_entity(data)
                return ET.fromstring(data)

            workbook = xml('xl/workbook.xml')
            date1904 = str(workbook.findtext('m:workbookPr/[@date1904]', '', NS)) in ('1', 'true')
            shared = _shared_strings(archive, names)
            date_styles = _date_styles(archive, names)
            rels = {item.get('Id'): item for item in xml('xl/_rels/workbook.xml.rels')}
            sheets, total_cells, seen_names = [], 0, set()
            for sheet in workbook.findall('m:sheets/m:sheet', NS):
                sheet_name = str(sheet.get('name') or '')
                if sheet_name in seen_names:
                    raise ValueError('工作表名称重复，无法确认读取对象')
                seen_names.add(sheet_name)
                relation = rels.get(sheet.get(f'{{{REL_NS}}}id'))
                if relation is None or relation.get('TargetMode') == 'External':
                    raise ValueError(f'工作表“{sheet_name}”引用无效或指向外部文件')
                target = relation.get('Target', '')
                path = posixpath.normpath(
                    target.lstrip('/') if target.startswith('/') else 'xl/' + target)
                if not path.startswith('xl/worksheets/'):
                    raise ValueError(f'工作表“{sheet_name}”路径无效')
                hyperlinks = _sheet_hyperlinks(archive, names, path, sheet_name) if keep_hyperlinks else {}
                root = xml(path)
                rows = []
                for row in root.findall('m:sheetData/m:row', NS):
                    number = int(row.get('r') or (len(rows) + 1))
                    cells = {}
                    for cell in row.findall('m:c', NS):
                        reference = cell.get('r', '')
                        match = CELL_REF.fullmatch(reference)
                        if not match:
                            raise ValueError(f'工作表“{sheet_name}”存在无效单元格坐标 {reference or "（空）"}；本次未导入')
                        index = column_index(reference)
                        value, kind, serial = _cell_value(cell, shared, date_styles, date1904)
                        formula_node = cell.find('m:f', NS)
                        formula = (formula_node.text or '').strip() if formula_node is not None else ''
                        if formula and not allow_formulas:
                            raise ValueError(f'工作表“{sheet_name}”单元格 {reference} 含公式；'
                                             '请将公式转换为值后重新导出（系统不执行公式）')
                        if len(value) > limits['max_cell_chars']:
                            raise ValueError(
                                f'工作表“{sheet_name}”单元格 {reference} 内容 {len(value)} 字符，'
                                f'超过上限 {limits["max_cell_chars"]}；本次整包未导入，请拆分或缩短后重试')
                        link = hyperlinks.get(reference, '')
                        if formula:
                            formula_cells.append({'sheet': sheet_name, 'cell': reference,
                                                  'formula': formula[:1000]})
                        if link:
                            hyperlink_cells.append({'sheet': sheet_name, 'cell': reference,
                                                    'target': link})
                        if value or formula or link:
                            cells[index] = {'column': match.group(1), 'value': value,
                                            'formula': formula[:1000] if formula else '',
                                            'hyperlink': link, 'type': kind, 'serial': serial}
                        total_cells += 1
                        if total_cells > limits['max_cells']:
                            raise ValueError('工作簿单元格过多；请按来源拆分文件后导入，本次未导入')
                    if cells:
                        rows.append((number, cells))
                    if len(rows) > limits['max_rows']:
                        raise ValueError(f'工作表“{sheet_name}”非空行超过 {limits["max_rows"]}；'
                                         '请拆分后导入，本次未导入')
                sheets.append({'name': sheet_name, 'rows': rows})
                if len(sheets) > limits['max_sheets']:
                    raise ValueError('工作表数量超过限制；请拆分后导入，本次未导入')

            media = []
            if collect_media:
                media = sorted({item for item in names
                                if item.startswith('xl/media/') or item.startswith('xl/embeddings/')
                                or item.startswith('xl/drawings/') or item == 'xl/vbaProject.bin'})
            if not sheets or not any(item['rows'] for item in sheets):
                raise ValueError('工作簿没有可读取的非空工作表')
            return {'sheets': sheets, 'media': media, 'formula_cells': formula_cells,
                    'hyperlink_cells': hyperlink_cells, 'limits': limits}
    except (zipfile.BadZipFile, KeyError, IndexError, ET.ParseError, TypeError, OverflowError) as error:
        raise ValueError('无法读取 xlsx 工作簿，请检查文件是否损坏或受密码保护') from error


def _sheet_hyperlinks(archive, names, path, sheet_name):
    link_path = posixpath.join(posixpath.dirname(path), '_rels',
                               posixpath.basename(path) + '.rels')
    if link_path not in names:
        return {}
    targets = {}
    for relation in ET.fromstring(archive.read(link_path)):
        if relation.get('TargetMode') == 'External' and relation.get('Id'):
            link = str(relation.get('Target') or '').strip()
            if re.match(r'^https?://', link, re.I) and len(link) <= 2000:
                targets[relation.get('Id')] = link
    if not targets:
        return {}
    root = ET.fromstring(archive.read(path))
    result = {}
    for item in root.findall('m:hyperlinks/m:hyperlink', NS):
        identifier = item.get('r:id') or item.get(f'{{{REL_NS}}}id')
        location = item.get('ref') or ''
        if identifier in targets and CELL_REF.fullmatch(location):
            result[location] = targets[identifier]
    return result


def read_workbook_letters(content, filename, **options):
    """Compatibility view used by the older contact importer: column letters."""
    workbook = read_workbook(content, filename, **options)
    tables = {}
    for sheet in workbook['sheets']:
        rows = []
        for number, cells in sheet['rows']:
            values = {cell['column']: cell['value'] for cell in cells.values()}
            if any(values.values()):
                rows.append((number, values))
        if rows:
            tables[sheet['name']] = rows
    return tables, workbook
