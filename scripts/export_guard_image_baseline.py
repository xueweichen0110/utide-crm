"""Read-only immutable-image comparison against the exported running test API.

Run on the server. Exports code only, never environment variables or credentials.
"""
import argparse
from datetime import datetime
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import subprocess
import tarfile

BASE='sha256:953cffdd198d56d51e2db420a2fe211c158780c7ac06760bea0036251288b70f'
CONTAINER='utide-mail-test-api-1'


def sha(data):
    return hashlib.sha256(data.replace(b'\r\r\n',b'\n').replace(b'\r\n',b'\n')).hexdigest()


def read_sources(archive):
    result={}
    with tarfile.open(fileobj=io.BytesIO(archive),mode='r:gz') as stream:
        for member in stream:
            if not member.isfile():continue
            p=PurePosixPath(member.name)
            if p.is_absolute() or '..' in p.parts or member.name in result:
                raise ValueError('Unsafe or duplicate exported path')
            result[member.name]=stream.extractfile(member).read()
    return result


def compare(live,image):
    return [{'path':name,'container_sha256':sha(live[name]),
             'image_sha256':sha(image[name]) if name in image else None}
            for name in sorted(live) if name not in image or sha(live[name])!=sha(image[name])]


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--source',type=Path,default=Path('/root/utide-releases/server-source-baseline-20261106-163127.tar.gz'))
    parser.add_argument('--output-root',type=Path,default=Path('/root/utide-releases'))
    args=parser.parse_args()
    with tarfile.open(args.source) as source:
        members=[m for m in source if m.name.endswith('/utide-mail-test-api-1-source.tar.gz')]
        if len(members)!=1:raise ValueError('Missing or duplicate test API export')
        live_bytes=source.extractfile(members[0]).read()
    live=read_sources(live_bytes)
    info=json.loads(subprocess.check_output(['docker','inspect',CONTAINER],text=True))[0]
    if info['Image']!=BASE:raise ValueError('Running test image changed; stop and capture a new baseline')
    out=args.output_root/('guard-full-baseline-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
    out.mkdir(parents=True,exist_ok=False)
    # No shell interpolation or arbitrary container path traversal. Read only paths
    # already present in the source-only export; missing image files are reported.
    code='''import io,json,pathlib,sys,tarfile
names=json.load(sys.stdin)
with tarfile.open(fileobj=sys.stdout.buffer,mode="w|gz") as archive:
    for name in names:
        rel=pathlib.PurePosixPath(name)
        if rel.is_absolute() or ".." in rel.parts:raise ValueError("Unsafe path")
        p=pathlib.Path("/app")/str(rel)
        if p.is_file() and not p.is_symlink():
            data=p.read_bytes();item=tarfile.TarInfo(name);item.size=len(data)
            archive.addfile(item,io.BytesIO(data))
'''
    def export(command):
        return subprocess.check_output(command+['python','-c',code],input=json.dumps(sorted(live)).encode())
    image_bytes=subprocess.check_output(
        ['docker','run','--rm','-i','--pull=never','--network','none','--entrypoint','python',BASE,'-c',code],
        input=json.dumps(sorted(live)).encode())
    current_bytes=export(['docker','exec','-i',CONTAINER])
    image=read_sources(image_bytes);current=read_sources(current_bytes)
    if set(current)!=set(live) or any(sha(current[n])!=sha(live[n]) for n in live):
        raise ValueError('Running source changed since the original export; capture a new complete baseline')
    changes=compare(live,image)
    diff=subprocess.check_output(['docker','diff',CONTAINER],text=True)
    source_roots=('/app/app','/app/scripts','/app/modules','/app/sql','/app/database','/app/tests')
    diff_lines=[line for line in diff.splitlines() if len(line)>2 and
                any(line[2:]==prefix or line[2:].startswith(prefix+'/') for prefix in source_roots)]
    report={'base_image_id':BASE,'container':CONTAINER,'source_archive_sha256':hashlib.sha256(args.source.read_bytes()).hexdigest(),
            'exported_live_files':len(live),'image_files_found':len(image),'changed_files':changes,
            'app_docker_diff':diff_lines,'mounts':[{'destination':m.get('Destination'),'type':m.get('Type'),'rw':m.get('RW')} for m in info.get('Mounts',[])]}
    (out/'image-source.tar.gz').write_bytes(image_bytes)
    (out/'container-source.tar.gz').write_bytes(current_bytes)
    (out/'comparison.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    package=out.with_suffix('.tar.gz')
    with tarfile.open(package,'w:gz') as archive:archive.add(out,arcname=out.name)
    Path(str(package)+'.sha256').write_text(hashlib.sha256(package.read_bytes()).hexdigest()+'  '+package.name+'\n',encoding='utf-8')
    print('核对源码文件：',len(live),'；与原始镜像不同：',len(changes))
    for item in changes:print(item['path'])
    print('核查包：',package)
    print('校验文件：',str(package)+'.sha256')
    print('未修改服务、配置、数据库或邮箱；仅运行无网络的临时源码读取容器。')


if __name__=='__main__':main()
