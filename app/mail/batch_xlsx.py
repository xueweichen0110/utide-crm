"""Bounded XLSX contact preview. Does not execute formulas or external links."""
import hashlib
import ipaddress
import io
import posixpath
import re
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import PurePosixPath
from urllib.parse import urlsplit

def name_key(value):
    return ' '.join(value.split()).casefold()


def normalize_contact(data):
    """Mail research accepts a company before its recipient is known; no CRM registration."""
    result={k:' '.join(data.get(k,'').split()) for k in ('company_name','contact_name','source')}
    if not result['company_name']:raise ValueError('缺少公司名称，请补充。')
    email=data.get('email','').strip().lower()
    if email and not re.fullmatch(r'[^\s<>@,;\x00-\x1f]+@[^\s<>@,;\x00-\x1f]+\.[^\s<>@,;\x00-\x1f]+',email):
        raise ValueError('邮箱格式无效，请核实。')
    website=data.get('website','').strip()
    if website:
        parts=urlsplit(website);host=parts.hostname or ''
        if parts.scheme not in ('http','https') or '.' not in host or parts.username or parts.password or any(c.isspace() for c in website):
            raise ValueError('官网地址无效。')
        try:ipaddress.ip_address(host)
        except ValueError:pass
        else:raise ValueError('请提供公司官网域名。')
    return dict(result,email=email,website=website)

NS = {'m': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
MAX_BYTES = 8 * 1024 * 1024
ALIASES = {
    '公司名称':'company_name', '公司':'company_name', 'company':'company_name', 'company_name':'company_name',
    '邮箱':'email', '电子邮箱':'email', 'email':'email', 'e-mail':'email',
    '联系人':'contact_name', '姓名':'contact_name', 'contact':'contact_name', 'contact_name':'contact_name',
    '职位':'job_title', 'job_title':'job_title', 'title':'job_title',
    '官网':'website', 'website':'website', '公司简介':'description', '简介':'description', 'description':'description',
    '业务需求':'requirements', '需求':'requirements', 'requirements':'requirements',
    '语言':'language', '沟通语言':'language', 'language':'language',
}


def parse_batch_xlsx(content, filename, sheet=None):
    if not isinstance(filename,str) or not filename.lower().endswith('.xlsx') or len(content)>MAX_BYTES:
        raise ValueError('请使用8MB以内的xlsx文件。')
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            entries=z.infolist()
            if len(entries)>1000 or sum(i.file_size for i in entries)>32*1024*1024 or len(set(z.namelist()))!=len(entries):
                raise ValueError('压缩内容超过限制或条目重复。')
            def xml(name):
                data=z.read(name)
                if b'<!DOCTYPE' in data.upper() or b'<!ENTITY' in data.upper():
                    raise ValueError('不支持外部实体。')
                return ET.fromstring(data)
            strings=[]
            if 'xl/sharedStrings.xml' in z.namelist():
                strings=[''.join(t.text or '' for t in e.findall('.//m:t',NS)) for e in xml('xl/sharedStrings.xml').findall('m:si',NS)]
            rels={r.get('Id'):r for r in xml('xl/_rels/workbook.xml.rels')}
            tables={}
            for s in xml('xl/workbook.xml').findall('m:sheets/m:sheet',NS):
                r=rels[s.get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id')]
                target=r.get('Target','')
                path=posixpath.normpath(target.lstrip('/') if target.startswith('/') else 'xl/'+target)
                if r.get('TargetMode')=='External' or not path.startswith('xl/worksheets/'):
                    raise ValueError('工作表引用无效。')
                rows=[]
                for row in xml(path).findall('m:sheetData/m:row',NS):
                    cells={}
                    for cell in row.findall('m:c',NS):
                        if cell.find('m:f',NS) is not None:
                            raise ValueError('请将公式转换为值后上传。')
                        ref=cell.get('r','')
                        if not re.fullmatch(r'[A-Z]{1,3}[1-9][0-9]*',ref): raise ValueError('单元格坐标无效。')
                        value=cell.findtext('m:v','',NS)
                        if cell.get('t')=='s': value=strings[int(value)]
                        elif cell.get('t')=='inlineStr': value=''.join(t.text or '' for t in cell.findall('.//m:t',NS))
                        if len(value)>6000: raise ValueError('单元格内容最多6000字。')
                        cells[re.sub(r'\d','',ref)]=value.strip()
                    if any(cells.values()): rows.append((int(row.get('r',len(rows)+1)),cells))
                    if len(rows)>121: raise ValueError('每张表最多100位联系人，顶部说明最多20行。')
                if rows: tables[s.get('name')]=rows
            if not tables: raise ValueError('工作表为空。')
            if sheet is None and len(tables)!=1:
                raise ValueError('存在多张非空工作表，请指定工作表：'+ '、'.join(tables))
            selected=sheet or next(iter(tables))
            if selected not in tables: raise ValueError('未找到所选工作表。')
            rows=tables[selected]
            headers=[]
            for index,(number,cells) in enumerate(rows):
                if number>20: break
                mapping={col:ALIASES[v.casefold()] for col,v in cells.items() if v.casefold() in ALIASES}
                if 'company_name' in mapping.values(): headers.append((index,mapping))
            if not headers: raise ValueError('前20行未找到公司名称表头，请核对。')
            if len(headers)>1: raise ValueError('前20行发现多处客户表头，请每张工作表保留一份名单。')
            header,mapping=headers[0]
            if len(set(mapping.values()))!=len(mapping):
                raise ValueError('表头存在重复字段列，请核对公司名称、邮箱等列。')
            result=[]
            seen={}
            filename=PurePosixPath(filename.replace('\\','/')).name[:200]
            for number,cells in rows[header+1:]:
                data={k:cells.get(col,'') for col,k in mapping.items()}
                if not any(data.values()): continue
                if len(result)>=100: raise ValueError('每张表最多100位联系人。')
                data.setdefault('contact_name','')
                data.setdefault('website','')
                data.setdefault('email','')
                data['source']=f'{filename} / {selected} / 第{number}行'
                state,error='ready',''
                try:
                    clean=normalize_contact(data)
                    data.update({k:clean[k] for k in ('company_name','email','contact_name','website','source')})
                    if not data['email']:error='邮箱待补充，可先调查或生成无收件人草稿。'
                    if data['email'] and data['email'] in seen:
                        original=seen[data['email']]
                        other=original['input']['company_name'] or original['input'].get('contact_name') or '未填写公司名称的记录'
                        error=f'与{other}邮箱重复，请核实。'
                        if name_key(original['input']['company_name'])!=name_key(data['company_name']):
                            state='needs_review'
                            original.update(state='needs_review',error=f'与{data["company_name"]}邮箱重复，请核实。')
                        else: state='duplicate'
                except ValueError as exc: state,error='invalid',str(exc)
                if error=='请提供公司名、有效联系人邮箱及资料来源。': error='邮箱格式无效，请核实。'
                item=dict(row_number=number,input=data,state=state,error=error)
                result.append(item)
                if state=='ready' and data['email']: seen[data['email']]=item
            if not result: raise ValueError('没有联系人数据行。')
            return dict(sheet=selected,rows=result,counts=dict(Counter(r['state'] for r in result)),file_hash=hashlib.sha256(content).hexdigest())
    except (zipfile.BadZipFile,KeyError,IndexError,ET.ParseError,TypeError,OverflowError) as exc:
        raise ValueError('无法读取xlsx工作簿，请检查文件。') from exc
