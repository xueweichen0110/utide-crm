"""Preserve original XLSX parts; insert artifact-authored cells at column T."""
import json,re,zipfile,copy,hashlib,posixpath,os
from pathlib import Path
from xml.etree import ElementTree as E
from xml.sax.saxutils import escape
import openpyxl
from openpyxl.utils import column_index_from_string as number,get_column_letter as letter

ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'outputs'/os.environ.get('UTIDE_V27_OUTPUT','v27-random20-20261114')
SOURCE=Path('C:/Users/sailo/Desktop/utide crm_去重比对_校准_有效信息汇总_v27_正式推送_20261114.xlsx')
DEST=OUT/os.environ.get('UTIDE_V27_FILENAME','v27_最新AI评级_随机20家及历史回填_20261114.xlsx')
NS={'s':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
data=json.loads((OUT/'writeback.json').read_text(encoding='utf-8'));ratings={v['row']:v['grade'] for v in data['rows']}
source_header=next(openpyxl.load_workbook(SOURCE,read_only=True)['AI客户线索筛选'].values)
already=source_header[19]=='最新AI线索评级'
def shift_ref(value):
 return re.sub(r'(\$?)([A-Z]{1,3})(\$?\d+)',lambda m:m[1]+letter(number(m[2])+1 if number(m[2])>=20 else number(m[2]))+m[3],value)
def shift_attrs(xml):
 return re.sub(r'(?<![\w:])(r|ref|sqref|activeCell|topLeftCell)="([^"]*)"',lambda m:m[1]+'="'+shift_ref(m[2])+'"',xml)
with zipfile.ZipFile(OUT/'cells.xlsx') as patch:
 strings=[]
 if 'xl/sharedStrings.xml' in patch.namelist():
  strings=[''.join(t.itertext()) for t in E.fromstring(patch.read('xl/sharedStrings.xml')).findall('s:si',NS)]
 authored={}
 for c in E.fromstring(patch.read('xl/worksheets/sheet1.xml')).findall('.//s:c',NS):
  addr=c.attrib['r'];v=c.find('s:v',NS)
  text=strings[int(v.text)] if c.attrib.get('t')=='s' else ''.join(c.find('s:is',NS).itertext()) if c.find('s:is',NS) is not None else v.text if v is not None else ''
  authored[addr]=text
assert authored['T1']=='最新AI线索评级' and all(authored[f'T{r}']==g for r,g in ratings.items())
with zipfile.ZipFile(SOURCE) as original:
 wb=E.fromstring(original.read('xl/workbook.xml'));rels=E.fromstring(original.read('xl/_rels/workbook.xml.rels'))
 rid=next(s.attrib['{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id'] for s in wb.findall('s:sheets/s:sheet',NS) if s.attrib['name']=='AI客户线索筛选')
 target='xl/'+next(x.attrib['Target'] for x in rels if x.attrib['Id']==rid)
 raw=original.read(target).decode('utf-8');parsed=E.fromstring(raw)
 assert not parsed.findall('.//s:f',NS),'Unexpected source formulas require a different insertion strategy'
 styles={int(r.attrib['r']):next((c.attrib.get('s','0') for c in r.findall('s:c',NS) if c.attrib['r'].startswith('S') and re.fullmatch(r'S\d+',c.attrib['r'])),'0') for r in parsed.findall('s:sheetData/s:row',NS)}
 xml=raw if already else shift_attrs(raw)
 def cols(m):
  items=[]
  for part in re.findall(r'<col\b[^>]*/>',m[0]):
   a=int(re.search(r'\bmin="(\d+)"',part)[1]);b=int(re.search(r'\bmax="(\d+)"',part)[1])
   ranges=[(a,b)] if b<20 else [(a+1,b+1)] if a>=20 else [(a,19),(21,b+1)]
   for lo,hi in ranges:
    text=re.sub(r'\bmin="\d+"',f'min="{lo}"',part);text=re.sub(r'\bmax="\d+"',f'max="{hi}"',text);items.append((lo,text))
  items.append((20,'<col min="20" max="20" width="22" customWidth="1"/>'))
  return '<cols>'+''.join(v for _,v in sorted(items))+'</cols>'
 if not already:
  xml=re.sub(r'<cols>.*?</cols>',cols,xml,flags=re.S)
  xml=re.sub(r'\bspans="(\d+):(\d+)"',lambda m:f'spans="{int(m[1])+(int(m[1])>=20)}:{int(m[2])+(int(m[2])>=20)}"',xml)
  xml=re.sub(r'\bcolId="(\d+)"',lambda m:f'colId="{int(m[1])+(int(m[1])>=19)}"',xml)
 def row_patch(m):
  opening,idx,body,end=m[1],int(m[2]),m[3],m[4]
  if idx!=1 and idx not in ratings:return m[0]
  if already:body=re.sub(r'<c\b[^>]*\br="T'+str(idx)+r'"[^>]*?(?:/>|>.*?</c>)','',body,flags=re.S)
  cell=f'<c r="T{idx}" s="{styles.get(idx,"0")}" t="inlineStr"><is><t>{escape(authored[f"T{idx}"])}</t></is></c>'
  found=next((c for c in re.finditer(r'<c\b[^>]*\br="([A-Z]+)\d+"',body) if number(c[1])>20),None)
  at=found.start() if found else len(body)
  return opening+body[:at]+cell+body[at:]+end
 xml=re.sub(r'(<row\b[^>]*\br="(\d+)"[^>]*>)(.*?)(</row>)',row_patch,xml,flags=re.S)
 changes={target:xml.encode('utf-8')}
 workbook=original.read('xl/workbook.xml').decode('utf-8')
 if not already:workbook=re.sub(r'(<definedName\b[^>]*>)([^<]*AI客户线索筛选![^<]*)(</definedName>)',lambda m:m[1]+shift_ref(m[2])+m[3],workbook)
 if workbook.encode()!=original.read('xl/workbook.xml'):changes['xl/workbook.xml']=workbook.encode()
 sheet_rels=posixpath.join(posixpath.dirname(target),'_rels',posixpath.basename(target)+'.rels')
 for rel in E.fromstring(original.read(sheet_rels)):
  if already:continue
  kind=rel.attrib['Type'].split('/')[-1];name=posixpath.normpath(posixpath.join(posixpath.dirname(target),rel.attrib['Target']))
  if kind=='comments':changes[name]=shift_attrs(original.read(name).decode()).encode()
  if kind=='vmlDrawing':
   vml=original.read(name).decode()
   vml=re.sub(r'<x:Column>(\d+)</x:Column>',lambda m:f'<x:Column>{int(m[1])+(int(m[1])>=19)}</x:Column>',vml)
   def anchor(m):
    vals=[x.strip() for x in m[1].split(',')]
    for i in (0,4):
     if int(vals[i])>=19:vals[i]=str(int(vals[i])+1)
    return '<x:Anchor>'+', '.join(vals)+'</x:Anchor>'
   vml=re.sub(r'<x:Anchor>([^<]+)</x:Anchor>',anchor,vml)
   changes[name]=vml.encode()
 with zipfile.ZipFile(DEST,'w',zipfile.ZIP_DEFLATED) as final:
  for item in original.infolist():final.writestr(copy.copy(item),changes.get(item.filename,original.read(item.filename)))
 with zipfile.ZipFile(DEST) as final:
  assert original.namelist()==final.namelist()
  for name in original.namelist():
   if name not in changes:assert original.read(name)==final.read(name)
before=openpyxl.load_workbook(SOURCE,read_only=False,data_only=False)
after=openpyxl.load_workbook(DEST,read_only=False,data_only=False)
assert before.sheetnames==after.sheetnames
checked=0;links=0;comments=0
for s in before:
 t=after[s.title]
 for row in s:
  for cell in row:
   col=cell.column+(not already and s.title=='AI客户线索筛选' and cell.column>=20);other=t.cell(cell.row,col)
   if already and s.title=='AI客户线索筛选' and cell.column==20 and cell.row in ratings:continue
   assert cell.value==other.value,(s.title,cell.coordinate,'value')
   assert cell.style_id==other.style_id,(s.title,cell.coordinate,'style')
   if cell.hyperlink:
    assert other.hyperlink and cell.hyperlink.target==other.hyperlink.target;links+=1
   if cell.comment:
    assert other.comment and cell.comment.text==other.comment.text;comments+=1
   checked+=1
s=after['AI客户线索筛选'];assert s['T1'].value=='最新AI线索评级' and s['U1'].value=='AI置信度'
assert sum(s.cell(r,20).value is not None for r in range(2,s.max_row+1))==len(ratings)
for row,value in ratings.items():assert s.cell(row,20).value==value
verification=dict(source_sha256=hashlib.sha256(SOURCE.read_bytes()).hexdigest(),output=str(DEST),sheets=len(after.sheetnames),original_cells_verified=checked,hyperlinks_preserved=links,comments_preserved=comments,ratings_written=len(ratings),column='T',reused_existing_T=already,changed_parts=list(changes))
(OUT/'workbook-verification.json').write_text(json.dumps(verification,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(verification,ensure_ascii=False))
