"""Repair test resources in already-built v5 images; never changes business code."""
import hashlib
from pathlib import Path
from scripts.build_mail_release_v5 import runtime_assets
from scripts.build_unified_mail_package import archive_bytes

ROOT=Path(__file__).resolve().parents[1]
NAME='utide-v5-test-assets-20261024-r1'


def build():
    files={'payload/'+name:data for name,data in runtime_assets().items()}
    files['Dockerfile']=b'ARG BASE_IMAGE\nFROM ${BASE_IMAGE}\nCOPY payload/ /opt/utide-v5/\n'
    files['README.md']='''# v5测试资源修复
仅补充模板、测试入口和测试辅助脚本，不修改app业务代码、数据库或任何运行中的容器。
解压后sha256sum -c SHA256SUMS。派生测试镜像后按run_runtime_tests.py验收，不能继续discover全部开发测试。
Dockerfile继承现有v5测试镜像，不安装依赖、不联网拉取新基础镜像。
正式环境仍使用完整统一r1包构建，禁止把测试镜像当正式镜像。
'''.encode()
    files['SHA256SUMS']=''.join(f'{hashlib.sha256(data).hexdigest()}  {name}\n' for name,data in sorted(files.items())).encode()
    p=ROOT/'dist'/(NAME+'.tar.gz')
    with p.open('xb') as stream:stream.write(archive_bytes({NAME+'/'+name:data for name,data in files.items()}))
    p.with_suffix(p.suffix+'.sha256').write_text(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+p.name+'\n',encoding='ascii')
    print(p)


if __name__=='__main__':build()
