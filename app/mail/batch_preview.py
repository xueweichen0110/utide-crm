"""Read-only upload summary. Cross-owner lookup exposes existence and salesperson names only."""
import re
import unicodedata
from collections import Counter
from difflib import SequenceMatcher
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from app.db import get_connection
from app.leads.service import LeadService


def customer_conflicts(principal,rows):
    LeadService.authorize(principal,'read')
    inputs=[dict(row_number=r['row_number'],name_key=' '.join(r['input'].get('company_name','').split()).lower(),
                 snapshot_key=''.join(c.casefold() for c in unicodedata.normalize('NFKC',r['input'].get('company_name','')) if c.isalnum()),
                 email=r['input'].get('email','').strip().lower()) for r in rows]
    if not inputs: return {}
    result={}
    with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
        cur.execute('SET TRANSACTION READ ONLY')
        cur.execute("SET LOCAL statement_timeout='5s'")
        # Match the supplied company exactly after whitespace/case normalization, or an exact contact email.
        # No other customer's name, contact, ID, email, history or mailbox data is selected or returned.
        cur.execute(r'''WITH uploaded AS (SELECT row_number,name_key,snapshot_key,email FROM jsonb_to_recordset(%s)
            AS x(row_number int,name_key text,snapshot_key text,email text))
            SELECT DISTINCT u.row_number,NULLIF(BTRIM(c.salesperson_name),'') AS salesperson_name
            FROM uploaded u JOIN customers c ON
                (u.name_key<>'' AND LOWER(REGEXP_REPLACE(BTRIM(c.customer_name),'\s+',' ','g'))=u.name_key)
                OR (u.email<>'' AND EXISTS(SELECT 1 FROM contacts t
                    WHERE t.customer_id=c.id AND LOWER(BTRIM(t.email))=u.email))''',(Jsonb(inputs),))
        matches=list(cur.fetchall())
        cur.execute("SELECT to_regclass(format('%I.wecom_customer_snapshot',current_schema())) AS snapshot_table")
        if cur.fetchone()['snapshot_table']:
            cur.execute('''WITH uploaded AS (SELECT row_number,name_key,snapshot_key,email FROM jsonb_to_recordset(%s)
                AS x(row_number int,name_key text,snapshot_key text,email text))
                SELECT DISTINCT u.row_number,NULLIF(BTRIM(c.sales_owner),'') AS salesperson_name
                FROM uploaded u JOIN wecom_customer_snapshot c
                ON u.snapshot_key<>'' AND c.normalized_customer_name=u.snapshot_key''',(Jsonb(inputs),))
            matches.extend(cur.fetchall())
    for row in matches:
        names=result.setdefault(row['row_number'],[])
        owner=row['salesperson_name']
        if owner and owner not in names: names.append(owner)
    return result


def fuzzy_name(value):
    """Conservative comparison key only; never treat this key as a confirmed identity."""
    text=unicodedata.normalize('NFKC',str(value or '')).casefold().strip()
    if len(text)>255: return ''
    text=re.sub(r'(?:有限责任公司|股份有限公司|有限公司|公司)$','',text)
    tokens=re.findall(r'[^\W_]+',text)
    suffixes={'co','company','ltd','limited','inc','incorporated','llc','corp','corporation','gmbh','ag','plc','pte','pvt','srl','bv'}
    while tokens and tokens[-1] in suffixes: tokens.pop()
    aliases={'pharmaceutical':'pharma','pharmaceuticals':'pharma','biotechnology':'biotech','biotechnologies':'biotech'}
    key=''.join(aliases.get(t,t) for t in tokens)
    if len(key)<4 or key in {'pharma','biotech','medical','trading','healthcare','医药','制药'}: return ''
    return key


def customer_suspicions(principal,rows):
    """Bounded server-only candidate names; return just uploaded row numbers and owner names."""
    LeadService.authorize(principal,'read')
    inputs=[]
    for row in rows:
        key=fuzzy_name(row['input'].get('company_name',''))
        if key:
            raw=unicodedata.normalize('NFKC',row['input'].get('company_name',''))
            prefix=''.join(c for c in raw.lower() if c.isalnum())[:3]
            snapshot_prefix=''.join(c.casefold() for c in raw if c.isalnum())[:3]
            inputs.append(dict(row_number=row['row_number'],name_key=key,prefix=prefix,snapshot_prefix=snapshot_prefix))
    if not inputs: return {}
    candidates=[]
    with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
        cur.execute('SET TRANSACTION READ ONLY')
        cur.execute("SET LOCAL statement_timeout='2s'")
        cur.execute('''WITH uploaded AS (SELECT row_number,name_key,prefix,snapshot_prefix FROM jsonb_to_recordset(%s)
            AS x(row_number int,name_key text,prefix text,snapshot_prefix text))
            SELECT u.row_number,c.company_name,c.salesperson_name FROM uploaded u
            CROSS JOIN LATERAL (
                SELECT c.customer_name AS company_name,NULLIF(BTRIM(c.salesperson_name),'') AS salesperson_name
                FROM customers c WHERE LEFT(REGEXP_REPLACE(LOWER(normalize(c.customer_name,NFKC)),'[^[:alnum:]]','','g'),3)=u.prefix
                ORDER BY ABS(LENGTH(REGEXP_REPLACE(normalize(c.customer_name,NFKC),'[^[:alnum:]]','','g'))-LENGTH(u.name_key)),c.id LIMIT 26
            ) c''',(Jsonb(inputs),))
        found=list(cur.fetchall())
        if any(n>25 for n in Counter(r['row_number'] for r in found).values()):
            raise ValueError('相近客户候选过多，请人工核实。')
        candidates.extend(found)
        cur.execute("SELECT to_regclass(format('%I.wecom_customer_snapshot',current_schema())) AS snapshot_table")
        if cur.fetchone()['snapshot_table']:
            cur.execute('''WITH uploaded AS (SELECT row_number,name_key,prefix,snapshot_prefix FROM jsonb_to_recordset(%s)
                AS x(row_number int,name_key text,prefix text,snapshot_prefix text))
                SELECT u.row_number,c.company_name,c.salesperson_name FROM uploaded u
                CROSS JOIN LATERAL (
                    SELECT c.customer_name AS company_name,NULLIF(BTRIM(c.sales_owner),'') AS salesperson_name
                    FROM wecom_customer_snapshot c WHERE LEFT(c.normalized_customer_name,3)=u.snapshot_prefix
                    ORDER BY ABS(LENGTH(c.normalized_customer_name)-LENGTH(u.name_key)),c.customer_code LIMIT 26
                ) c''',(Jsonb(inputs),))
            found=list(cur.fetchall())
            if any(n>25 for n in Counter(r['row_number'] for r in found).values()):
                raise ValueError('相近客户候选过多，请人工核实。')
            candidates.extend(found)
    keys={row['row_number']:row['name_key'] for row in inputs}
    result={}
    for row in candidates:
        candidate=fuzzy_name(row['company_name'])
        if not candidate or SequenceMatcher(None,keys[row['row_number']],candidate,autojunk=False).ratio()<0.86: continue
        owners=result.setdefault(row['row_number'],[])
        owner=row['salesperson_name']
        if owner and owner not in owners: owners.append(owner)
    return result


def label(value):
    text=' '.join(str(value or '').split())[:160]
    return re.sub(r'([\\`*_\[\]<>])',r'\\\1',text)


def summarize(rows,conflicts,crm_checked,suspected=None,fuzzy_checked=True):
    issues=[]
    for row in rows:
        data=row['input']
        company=label(data.get('company_name') or data.get('contact_name') or '未填写公司名称的记录')
        if row.get('error'): issues.append(f'- **{company}**：{label(row["error"])}')
        if row['row_number'] in conflicts:
            owners='、'.join(label(n) for n in sorted(conflicts[row['row_number']]))
            detail=f'跟进销售为{owners}，具体事宜可与他核实。' if owners else '跟进销售暂未明确，请联系管理员核实。'
            issues.append(f'- **{company}**：公司现有客户名单中已存在，{detail}')
        elif row['row_number'] in (suspected or {}):
            owners='、'.join(label(n) for n in sorted(suspected[row['row_number']]))
            detail=f'跟进销售为{owners}，请与他核实是否为同一家公司。' if owners else '跟进销售暂未明确，请联系管理员核实是否为同一家公司。'
            issues.append(f'- **{company}**：发现名称相近的现有客户，{detail}')
    if crm_checked is False: issues.append('- CRM客户查重暂未完成，请稍后核实。')
    elif crm_checked is True and not fuzzy_checked: issues.append('- 名称相近客户核查暂未完成，请人工核实。')
    if not issues: return f'读取到{len(rows)}条客户记录，请继续发送处理要求。'
    return f'读取到{len(rows)}条客户记录，其中：\n\n'+'\n'.join(issues)+'\n\n请继续发送处理要求。'
