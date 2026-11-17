"""Freeze owner-scoped originals for MIME; never parse documents or expose bytes to AI."""
import hashlib,os,re,uuid
from pathlib import Path
from app.document_files import FileService,ROOT as DOCUMENT_ROOT

MAX_TOTAL=8*1024*1024
MAX_RAW=12*1024*1024
TYPES={'pdf':'application/pdf','docx':'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
       'xlsx':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'}

def safe_path(root,*parts):
    root=Path(root).absolute();path=root
    if root.is_symlink():raise ValueError('attachment_path_unsafe')
    for part in parts:
        path=path/part
        if path.is_symlink():raise ValueError('attachment_path_unsafe')
    if not path.resolve().is_relative_to(root.resolve()):raise ValueError('attachment_path_unsafe')
    return path

class AttachmentStore:
    def __init__(self,root=None,files=None):
        self.root=Path(root) if root is not None else DOCUMENT_ROOT/'mail_bound'
        self.files=files or FileService()
    def freeze(self,actor,file_ids):
        ids=[str(uuid.UUID(str(value))) for value in file_ids]
        if len(ids)>5 or len(ids)!=len(set(ids)):raise ValueError('attachments_count_or_duplicate')
        items=[];total=0;tag=hashlib.sha256(actor.encode()).hexdigest()[:32]
        for identifier in ids:
            directory=safe_path(self.files.root,tag,identifier)
            meta=self.files.metadata(actor,identifier);kind=meta['file_type']
            if kind not in TYPES:raise ValueError('attachment_type_unsupported')
            source=safe_path(self.files.root,tag,identifier,'source.'+kind)
            with source.open('rb') as stream:data=stream.read(MAX_TOTAL+1)
            total+=len(data)
            if total>MAX_TOTAL:raise ValueError('attachments_total_too_large')
            checksum=hashlib.sha256(data).hexdigest()
            if not data or checksum!=meta['sha256']:raise ValueError('attachment_source_changed')
            filename=meta['filename']
            if not filename or len(filename)>200 or any(c in filename for c in '\r\n\x00/\\'):raise ValueError('attachment_filename_invalid')
            dest=safe_path(self.root,tag,checksum);dest.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
            if not dest.exists():
                temp=dest.with_name(checksum+'.'+uuid.uuid4().hex+'.tmp')
                with temp.open('xb') as stream:stream.write(data)
                os.chmod(temp,0o600);temp.replace(dest)
            item={'file_id':identifier,'owner_tag':tag,'filename':filename,'size':len(data),
                'sha256':checksum,'content_type':TYPES[kind]}
            self.load(item);items.append(item)
        return items
    def load(self,item):
        if not re.fullmatch(r'[0-9a-f]{32}',item.get('owner_tag','')) or not re.fullmatch(r'[0-9a-f]{64}',item.get('sha256','')):raise ValueError('attachment_reference_invalid')
        if not isinstance(item.get('size'),int) or not 0<item['size']<=MAX_TOTAL:raise ValueError('attachment_size_invalid')
        path=safe_path(self.root,item['owner_tag'],item['sha256'])
        with path.open('rb') as stream:data=stream.read(MAX_TOTAL+1)
        if len(data)!=item['size'] or hashlib.sha256(data).hexdigest()!=item['sha256']:raise ValueError('attachment_blob_changed')
        return data

DEFAULT_STORE=AttachmentStore()

def public_attachments(items):
    return [{k:item[k] for k in ('file_id','filename','size','sha256','content_type')} for item in items]

def add_attachments(message,items):
    if len(items)>5 or sum(item['size'] for item in items)>MAX_TOTAL:raise ValueError('attachments_total_too_large')
    for item in items:
        main,sub=item['content_type'].split('/',1)
        message.add_attachment(DEFAULT_STORE.load(item),maintype=main,subtype=sub,filename=item['filename'])

def unwrap_attachments(message,expected):
    """Allow only the frozen originals. Never drop an unknown attachment silently."""
    if not expected:return message
    if len(expected)>5 or message.get_content_type()!='multipart/mixed':raise ValueError('Attachment structure changed')
    parts=list(message.iter_parts())
    if len(parts)!=len(expected)+1:raise ValueError('Attachment count changed')
    for part,item in zip(parts[1:],expected):
        raw=part.get_payload(decode=True)
        if part.is_multipart() or part.defects or part.get_content_disposition()!='attachment' or part.get_filename()!=item['filename'] or part.get_content_type()!=item['content_type']:raise ValueError('Attachment metadata changed')
        if not isinstance(raw,bytes) or len(raw)!=item['size'] or hashlib.sha256(raw).hexdigest()!=item['sha256']:raise ValueError('Attachment bytes changed')
        if any(len(part.get_all(name,[]))>1 for name in ('Content-Type','Content-Disposition','Content-Transfer-Encoding')):raise ValueError('Duplicate attachment header')
    return parts[0]
