"""Thin adapters for existing document engines. No LLM calls or bespoke parsers."""
import json
import os
from pathlib import Path
import subprocess
from urllib.parse import urlsplit

import requests

ROOT=Path(__file__).resolve().parents[1]
MAX_CHARS=2_000_000
MAX_BLOCKS=5000


def project_docling(document):
    blocks=[];warnings=[];visited=set();chars=0
    def add(reference,text,location):
        nonlocal chars
        if not isinstance(text,str) or not text.strip():return
        parts=list(range(0,len(text),4000))
        for part,start in enumerate(parts):
            chunk=text[start:start+4000]
            if len(blocks)>=MAX_BLOCKS or chars+len(chunk)>MAX_CHARS:
                if 'content_limit' not in warnings:warnings.append('content_limit')
                return
            suffix='' if len(parts)==1 else ':'+str(part+1)
            blocks.append({'id':reference+suffix,'text':chunk,'location':location})
            chars+=len(chunk)
    def add_table(reference,item,location):
        # One block per row, cells joined with their column headers. Per-cell blocks made a wide
        # sheet unusable: too many tiny blocks for the 10-block page size and no row boundary.
        cells=(item.get('data') or {}).get('table_cells',[])
        if not cells:return
        headers={};rows={}
        for cell in cells:
            row=int(cell.get('start_row_offset_idx',0))+1
            column=int(cell.get('start_col_offset_idx',0))+1
            text=(cell.get('text') or '').strip()
            if row==1:
                if text:headers[column]=text
                continue
            rows.setdefault(row,[]).append((column,text))
        width=max([column for column in headers]+[column for cells_ in rows.values() for column,_ in cells_] or [0])
        if headers:add(reference+'/header',
            '表头: '+' | '.join(f'{column}={headers[column]}' for column in sorted(headers)),
            dict(location,row=1,columns=width,role='header'))
        for row in sorted(rows):
            values=[]
            for column,text in sorted(rows[row]):
                if not text:continue
                name=headers.get(column)
                values.append(f'{name}={text}' if name else f'列{column}={text}')
            if not values:continue
            add(reference+'/row/'+str(row),f'行{row}: '+' | '.join(values),
                dict(location,row=row,columns=width,role='data'))
    def visit(reference):
        if reference in visited or len(visited)>10000:return
        visited.add(reference)
        try:
            _,collection,index=reference.split('/')
            item=document[collection][int(index)]
        except (KeyError,ValueError,IndexError,TypeError):return
        prov=item.get('prov') or []
        location={'source_ref':reference}
        if prov and isinstance(prov[0],dict):
            location.update(page=prov[0].get('page_no'),bbox=prov[0].get('bbox'))
        if collection=='tables':add_table(reference,item,location)
        else:add(reference,item.get('text',''),location)
        for child in item.get('children',[]):
            if isinstance(child,dict) and isinstance(child.get('$ref'),str):visit(child['$ref'])
    for child in (document.get('body') or {}).get('children',[]):
        if isinstance(child,dict) and isinstance(child.get('$ref'),str):visit(child['$ref'])
    # Some service versions omit body refs. Preserve their source arrays in that case.
    if not blocks:
        for collection in ('texts','tables'):
            for index in range(len(document.get(collection,[]))):visit(f'#/{collection}/{index}')
    if not blocks:warnings.append('no_extractable_content')
    return {'engine':'docling','blocks':blocks,'warnings':warnings}


def docling_parse(path,kind):
    base=os.getenv('UTIDE_DOCUMENT_SERVICE_URL','').strip().rstrip('/')
    parsed=urlsplit(base)
    if parsed.scheme not in ('http','https') or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError('document_service_not_configured')
    headers={'accept':'application/json'}
    key=os.getenv('UTIDE_DOCUMENT_SERVICE_KEY','')
    if key:headers['X-Api-Key']=key
    # Only upload bytes to the operator-configured service. No user-supplied source URLs.
    options={'from_formats':kind,'to_formats':'json','image_export_mode':'placeholder','include_images':'false',
        'do_ocr':'true','do_table_structure':'true','table_mode':'accurate','do_picture_description':'false',
        'do_chart_extraction':'false','do_code_enrichment':'false','do_formula_enrichment':'false',
        'document_timeout':'110','abort_on_error':'false'}
    with path.open('rb') as file,requests.post(base+'/v1/convert/file',headers=headers,
            files={'files':(path.name,file)},data=options,timeout=(5,120),allow_redirects=False,stream=True) as response:
        if response.status_code!=200:raise ValueError('document_service_failed')
        chunks=[];size=0
        for chunk in response.iter_content(65536):
            size+=len(chunk)
            if size>8*1024*1024:raise ValueError('document_response_too_large')
            chunks.append(chunk)
    value=json.loads(b''.join(chunks))
    if value.get('status') not in ('success','partial_success'):raise ValueError('document_service_failed')
    document=(value.get('document') or {}).get('json_content')
    if not isinstance(document,dict):raise ValueError('invalid_document_response')
    result=project_docling(document)
    if value.get('status')=='partial_success':result['warnings'].append('partial_conversion')
    return result


def parse_document(path,kind,mode='auto'):
    if kind=='pdf' and mode!='structured':
        modules=os.getenv('UTIDE_DOCUMENT_NODE_MODULES',str(ROOT/'utide-crm-tools/node_modules'))
        try:
            result=subprocess.run([os.getenv('NODE_EXECUTABLE','node'),str(ROOT/'modules/document_reader/pdf.mjs')],
                input=json.dumps({'file':str(path),'modules':modules}),capture_output=True,text=True,timeout=25,check=False)
            if result.returncode or len(result.stdout)>4*1024*1024:raise ValueError('native_pdf_unavailable')
            value=json.loads(result.stdout)
            if value.get('blocks') and not value.get('needs_ocr'):return value
            if not os.getenv('UTIDE_DOCUMENT_SERVICE_URL'):
                return dict(value,warnings=list(dict.fromkeys(value.get('warnings',[])+['ocr_service_required'])))
        except (OSError,ValueError,subprocess.TimeoutExpired):
            if not os.getenv('UTIDE_DOCUMENT_SERVICE_URL'):raise ValueError('document_engine_unavailable') from None
    return docling_parse(path,kind)
