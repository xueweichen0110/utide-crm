"""Assemble the reviewed API + exact-live-source channel delta without changing old kits."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile


ROOT = Path(__file__).resolve().parents[1]
NAME = 'utide-mail-alignment-20261118-r1'
OUT = ROOT / 'outputs' / NAME
CHANNEL = ROOT / 'outputs/wecom-channel-alignment-20261118-r1'
API = ROOT / 'outputs/mail-api-alignment-20261118-r3'
LIVE = Path('C:/Users/sailo/Desktop/服务器/mail-merge-baseline-20261118-023008/gateway-source')
TAR = Path('C:/Users/sailo/Desktop/wecom-live-dist-20261118-104115.tar.gz')


def sha(data):
    return hashlib.sha256(data).hexdigest()


def node(*args, **kw):
    return subprocess.run(['node', *map(str, args)], check=True, **kw)


def verify_channel_installer():
    manifest = json.loads((CHANNEL / 'MANIFEST.json').read_text())
    mapping = json.loads((LIVE / 'PATHS.json').read_text())
    with tempfile.TemporaryDirectory(prefix='channel-install-check-', dir=ROOT / 'outputs') as tmp:
        directory = Path(tmp)
        roots = {'channel': directory / 'channel', 'plugin': directory / 'plugin'}
        with tarfile.open(TAR) as archive:
            for item in manifest['files']:
                if item['component'] == 'channel':
                    data = archive.extractfile(item['path']).read()
                else:
                    original = manifest['roots']['plugin'] + '/' + item['path']
                    data = (LIVE / mapping[original]['file']).read_bytes()
                assert sha(data) == item['before'], item['path']
                payload = (CHANNEL / item['payload']).read_bytes()
                assert sha(payload) == item['after'], item['path']
                dest = roots[item['component']] / item['path']
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(data)
        args = ['--channel-root', roots['channel'], '--plugin-root', roots['plugin']]
        install = CHANNEL / 'install.mjs'
        node(install, '--check', *args, capture_output=True)
        unknown = roots['channel'] / manifest['files'][0]['path']
        original = unknown.read_bytes()
        unknown.write_text('// unknown source')
        result = subprocess.run(['node',str(install),'--check',*map(str,args)], capture_output=True)
        assert result.returncode != 0, 'Unknown live source must block installation'
        unknown.write_bytes(original)
        result = node(install, '--apply', *args, '--backup-root', directory / 'backups', capture_output=True, text=True, encoding='utf-8')
        backup = next(line.split('=',1)[1] for line in result.stdout.splitlines() if line.startswith('BACKUP='))
        for item in manifest['files']:
            assert sha((roots[item['component']] / item['path']).read_bytes()) == item['after']
        node(install, '--check', *args, capture_output=True)
        node(install, '--rollback', '--backup', backup, *args, capture_output=True)
        for item in manifest['files']:
            assert sha((roots[item['component']] / item['path']).read_bytes()) == item['before']
    print('Channel install simulation: preflight, unknown-baseline rejection, apply/readback, rollback passed')


def main():
    assert not OUT.exists(), 'Do not overwrite a release'
    assert sha(TAR.read_bytes()) == '9765f2fa95f4c2e61136af171bfd3821b1006924956e3c36840c43647430c08d'
    verify_channel_installer()
    for item in json.loads((CHANNEL / 'MANIFEST.json').read_text())['files']:
        node('--check', CHANNEL / item['payload'], capture_output=True)
    OUT.mkdir()
    api_out = OUT / 'api'
    for source in API.rglob('*'):
        rel = source.relative_to(API)
        if '__pycache__' in rel.parts or 'local-verification-source' in rel.parts:
            continue
        if source.is_file():
            dest = api_out / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, dest)
    channel_out = OUT / 'channel'
    channel_out.mkdir()
    for name in ('MANIFEST.json', 'install.mjs'):
        shutil.copyfile(CHANNEL / name, channel_out / name)
    shutil.copytree(CHANNEL / 'payload', channel_out / 'payload')
    shutil.copyfile(ROOT / 'scripts/mail_alignment_release_20261118.py', OUT / 'release.py')
    shutil.copyfile(ROOT / 'scripts/deploy_mail_api_alignment_20261118.py', OUT / 'deploy_api.py')
    shutil.copyfile(ROOT / 'docs/mail-test-production-diff-20261118.md', OUT / 'SOURCE-DIFF.md')
    (OUT / 'README.md').write_text('''# 邮件修复统一交付 20261118-r1

## 内容与边界

- API：在正式bf63caaf实际基线上合并HTML改稿、部分字段继承、脱敏诊断及发送回执四文件；保留权限/锁/版本/防重、正式热修和名单功能。
- 通道：实际npm插件自带conversation副本同步名单补丁，名单不走CRM直提；短确认格式、正确导入入口说明、上传原进度流终态与后续Agent新流。
- 7个通道/全局文件逐一校验真实before/after，未知指纹停止；备份并可精确恢复。
- 不迁移数据库、不调用发送、不启动任何定时同步、不改其他CRM表Webhook。
- apply会重建正式API并重启共享Gateway一次，测试与正式通道都会短暂重连，请在空闲窗口执行。

## 服务器执行

```bash
sha256sum -c SHA256SUMS
python3 release.py build
python3 release.py check
python3 release.py apply
```

build只构建与测试；标签alignment-20261118-r3已存在时停止，不覆盖。
check验证两组件实际指纹、受管四文件链、env与空发送队列，不改运行源码/配置。
apply只更新env的API镜像变量，保持其他配置；API健康后安装7文件并重启Gateway。
每步失败即停止，不重复整组apply；以BACKUP定位恢复，不回滚业务数据。

## 回滚边界

API原镜像固定bf63caaf，env备份会打印BACKUP。回滚需恢复该备份env并经现有受管入口只重建API。
通道备份在Gateway内打印BACKUP，可运行 /tmp/utide-mail-alignment-20261118-r1/install.mjs
--rollback --backup <该目录>，随后重启Gateway。安装器核对每个备份与现网指纹，不覆盖未知修改。
不要用更早r13镜像回滚，不删除新增名单或邮件记录。

## 验证状态

本地：API75项全过；独立名单158项157过/1跳过；通道分流4项、进度6项、描述/短格式4项通过。
安装器模拟验证未知指纹拒绝、7文件写后校验和精确回滚通过；7文件语法检查通过。
未执行本包服务器构建、部署、真实PG/SMTP或14家Agent验收。不同测试套数不相加。

## 必须如实保留的限制

本次热修不含通用自然语言确认解释器。长句确认仍需独立的可信语义解释与授权绑定验证，不能宣称已修。
本次先用卡片选项/编号验收实际名单写入；不让模型另建确认问题。
智能表格当前API返回301085 invalid docid，且行访问范围未核实；不能宣称同步可用，也不自动设权限标记为1。
先验收Agent→PG14家及重复确认无新增，再修docid/核实表格范围、做一次授权同步与回读，最后开启唯一邮件定时入口。
''', encoding='utf-8')
    sums = []
    for path in sorted(OUT.rglob('*')):
        if path.is_file():
            sums.append(sha(path.read_bytes()) + '  ' + path.relative_to(OUT).as_posix() + '\n')
    (OUT / 'SHA256SUMS').write_text(''.join(sums), encoding='utf-8', newline='\n')
    archive_path = ROOT / 'dist' / (NAME + '.tar.gz')
    assert not archive_path.exists()
    with tarfile.open(archive_path, 'w:gz') as archive:
        archive.add(OUT, arcname=NAME)
    Path(str(archive_path) + '.sha256').write_text(sha(archive_path.read_bytes()) + '  ' + archive_path.name + '\n', newline='\n')
    print(archive_path)
    print(sha(archive_path.read_bytes()))


if __name__ == '__main__':
    main()
