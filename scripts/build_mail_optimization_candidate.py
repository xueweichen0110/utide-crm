"""Explicitly scoped test candidate; no production installer or private artifacts."""
from pathlib import Path
import hashlib
from scripts.build_unified_mail_package import archive_bytes

ROOT = Path(__file__).resolve().parents[1]
NAME = 'utide-mail-optimization-20261023-candidate-v3'


def build():
    files = {}
    for folder, patterns in {
        'app/mail': ('*.py',),
        'modules/iqs_search': ('*.mjs', '*.md'),
        'modules/wecom_entry': ('*.py', '*.mjs', '*.md'),
        'openclaw-handoff/workspace/wecom-crm/skills': ('*.md',),
    }.items():
        for pattern in patterns:
            for path in (ROOT/folder).rglob(pattern):
                files[path.relative_to(ROOT).as_posix()] = path.read_bytes()
    names = ['app/api.py', 'scripts/bind_mail_account.py',
        'scripts/patch_wecom_ui.py', 'scripts/patch_wecom_mail_batch.py',
        'scripts/diagnose_mail_confirmations.py', 'scripts/diagnose_mail_usage.py',
        'scripts/diagnose_mail_exec.py', 'scripts/build_mail_optimization_candidate.py',
        'docs/mail-optimization-handoff-20261023.md',
        'docs/superpowers/plans/2026-10-23-mail-task-boundaries.md',
        'openclaw-handoff/channel-ui/utide-wecom-ui.mjs',
        'openclaw-handoff/channel-ui/utide-mail-batch.mjs',
        'utide-crm-tools/src/index.ts', 'utide-crm-tools/src/index.test.ts',
        'utide-crm-tools/package.json', 'utide-crm-tools/openclaw.plugin.json',
        'utide-crm-tools/dist/index.js', 'utide-crm-tools/bridge-routing.mjs',
        'utide-crm-tools/bridge-routing.d.mts']
    names += [p.relative_to(ROOT).as_posix() for p in (ROOT/'tests').glob('test_mail*.py')]
    for name in names:
        files[name] = (ROOT/name).read_bytes()
    files['README.md'] = '''# 邮箱优化测试候选包

本包是源码与测试候选，不是完整生产部署包。禁止直接覆盖服务器或以此宣布全部需求已完成。
先阅读 docs/mail-optimization-handoff-20261023.md，里面列有已验证修改与阻塞项。

已验证：取消自动签名、终端凭据保存、附件上下文字段升级、脱敏凭证本地拒绝。
未完成：实际搜索脚本接线、模型上下文裁剪、可信默认保存授权链路、线上凭证根因。
Skill中的默认保存规则已更新，后端仍保留预览/凭证协议；不能仅安装Skill宣称完整自动保存已实现。

使用方式：解压后先执行 sha256sum -c SHA256SUMS；在现有项目的独立测试副本中审阅和合并。
不带密钥、邮箱数据或数据库。没有自动生产安装入口，也不会重启服务。
现有服务继续使用原部署版本。后续正式发布须通过交接文档列出的验收并产生新包。

搜索入口核验（服务器只读）：
    find /root/openclaw-data/workspace/wecom-crm-production/skills -maxdepth 4 -type f -name '*.mjs' -print
只回传文件名，先确认真正的搜索执行脚本再读取源码；不要回传任何凭据配置。
'''.encode()
    files['SHA256SUMS'] = ''.join(f'{hashlib.sha256(data).hexdigest()}  {name}\n'
        for name,data in sorted(files.items())).encode()
    output = ROOT/'dist'/(NAME+'.tar.gz')
    data = archive_bytes({NAME+'/'+name:body for name,body in files.items()})
    output.parent.mkdir(exist_ok=True)
    with output.open('xb') as stream:
        stream.write(data)
    output.with_suffix(output.suffix+'.sha256').write_text(
        hashlib.sha256(data).hexdigest()+'  '+output.name+'\n', encoding='ascii')
    print(output)


if __name__ == '__main__':
    build()
