"""Build the mail-optimization v4 test candidate. Never overwrites an existing package."""
import hashlib
import re
from pathlib import Path
from scripts.build_unified_mail_package import archive_bytes

ROOT = Path(__file__).resolve().parents[1]
NAME = 'utide-mail-optimization-20261023-candidate-v4'
FORBIDDEN_PATH_PARTS = ('.private', '.git', 'node_modules', '__pycache__')

FILES = {
    'app/api.py', 'app/mail/accounts.py', 'app/mail/auto_save.py', 'app/mail/batch.py',
    'app/mail/batch_generation.py', 'app/mail/batch_preview.py', 'app/mail/batch_store.py',
    'app/mail/batch_xlsx.py', 'app/mail/idle.py', 'app/mail/pilot.py', 'app/mail/setup.py',
    'app/mail/setup_api.py', 'app/mail/store.py', 'app/mail/sync.py', 'app/mail/sync_control.py',
    'modules/wecom_entry/tools/patch_channel.py',
    'scripts/bind_mail_account.py', 'scripts/patch_wecom_ui.py', 'scripts/patch_wecom_mail_batch.py',
    'scripts/diagnose_mail_confirmations.py', 'scripts/diagnose_mail_usage.py',
    'scripts/diagnose_mail_exec.py', 'scripts/diagnose_mail_token_root_cause.py',
    'scripts/build_mail_optimization_candidate.py', 'scripts/build_mail_optimization_v4.py',
    'docs/mail-optimization-handoff-20261023.md',
    'openclaw-handoff/channel-ui/utide-wecom-ui.mjs',
    'openclaw-handoff/channel-ui/utide-mail-batch.mjs',
    'utide-crm-tools/src/index.ts', 'utide-crm-tools/src/index.test.ts',
    'utide-crm-tools/package.json', 'utide-crm-tools/openclaw.plugin.json',
    'utide-crm-tools/dist/index.js', 'utide-crm-tools/dist/index.d.ts',
    'utide-crm-tools/bridge-routing.mjs', 'utide-crm-tools/bridge-routing.d.mts',
    'utide-crm-tools/save-grant.mjs', 'utide-crm-tools/save-grant.d.mts',
    'utide-crm-tools/README.md', 'utide-crm-tools/DEPLOYMENT-NOTES.zh-CN.md',
}

GLOBS = {
    'modules/iqs_search': ('*.mjs', '*.md'),
    'modules/wecom_entry': ('*.py', '*.mjs', '*.md'),
    'openclaw-handoff/workspace/wecom-crm/skills': ('*.md',),
    'tests': ('test_mail*.py',),
}

README = '''# 邮箱优化候选包 v4（测试候选，不是正式发布包）

本包只包含源码、脚本与测试候选；不含密钥、授权码、数据库数据、邮件正文或会话数据库。
未部署、未在生产验证；禁止直接覆盖服务器目录或以此宣布需求已完成。
先读 docs/mail-optimization-handoff-20261023.md 的"已验证/未完成/线上限制"。

## 本次包含的关键改动
- 搜索质量：modules/iqs_search/evidence.mjs 提取带来源的证据片段（联系方式/业务事实），长文末尾不再被静默丢弃。
- 搜索与抓取预算：budget.mjs 按"可信任务范围"记账，每公司最多 2 次搜索、4 个不同页面；失败计数、重复复用、账本按 actor 隔离。
- 任务边界：task-scope.mjs 用 HMAC 任务凭证确定 actor/task/company；模型参数不能重置预算。新附件不继承旧公司；research-budget 的 writingHandoff 只交接白名单事实，不传研究原文。
- 自动存草稿：通道按用户原始消息判定意图并签发签名授权（save-grant.mjs），插件只携带、后端 app/mail/auto_save.py 校验后直接保存；明确"不保存"只返回正文。权限、版本、幂等、审计保留。
- 凭证根因：pilot.record_receipt 记录长度/前缀/哈希与待处理状态（不记原文、不删除、不重试）；scripts/diagnose_mail_token_root_cause.py 只读区分脱敏占位与实际提交值。

## 预检（在服务器测试副本中执行）
1. sha256sum -c SHA256SUMS
2. 解压到独立目录，与现有部署 diff，逐文件确认后再合并；不整目录覆盖。
3. 编译插件：cd utide-crm-tools && npm run build（须先确认 dist/index.js 已重新生成，不可用旧产物）。
4. 测试：node --test modules/iqs_search/*.test.mjs；node --test modules/wecom_entry/tests/*.mjs；
   cd utide-crm-tools && npx vitest run；python -m unittest discover -s tests -p "test_mail*.py"。
5. 先部署到测试 API（18001）与测试机器人，人工验证后再考虑生产（18002）。

## 安装顺序（测试环境）
1. 备份：cp -a <现有部署目录> <备份目录>-$(date +%F-%H%M)；记录当前 dist/index.js 与 package.json 版本。
2. 合并 app/（api.py、mail/*.py）与 modules/（iqs_search、wecom_entry）到部署副本。
3. 安装插件：重新编译并用插件构建命令产出包，替换 utide-crm-tools 的 dist 与 save-grant.mjs；保留 bridge.key 不动。
4. 通道补丁：python scripts/../../modules/wecom_entry/tools/patch_channel.py --plugin-dir <插件目录>（先不加 --apply 做检查）。
5. 搜索脚本：把 modules/iqs_search/*.mjs 复制到服务器对应技能目录，并为可信运行器配置 UTIDE_IQS_TASK_KEY_FILE 与 UTIDE_IQS_BUDGET_DIR；模型可写目录不得包含密钥。
6. 重启相关服务；共享 OpenClaw 重启会影响两个机器人，先通知使用者。

## 回滚
1. 停止相关服务；用第 1 步备份整体还原目录（含 dist/index.js 与 package.json）。
2. 若只回滚入口补丁：用 patch_channel.py 当时生成的备份目录还原 dist/src/monitor.js 与 dm-policy.js。
3. 删除新增的 .utide-iqs-budget 与 .utide-save-grants 目录（如不再使用），不要删除业务数据库记录。
4. 回滚后必须重新检查本人邮箱草稿状态与批次状态；已保存草稿不会因回滚而消失。
5. 回滚不改数据库结构；本次改动未包含迁移脚本。
'''.encode()


def collect():
    files = {}
    for folder, patterns in GLOBS.items():
        for pattern in patterns:
            for path in (ROOT / folder).rglob(pattern):
                files[path.relative_to(ROOT).as_posix()] = path.read_bytes()
    for name in FILES:
        path = ROOT / name
        if not path.is_file():
            raise SystemExit('缺少待打包文件：' + name)
        files[name] = path.read_bytes()
    files['README.md'] = README
    for name, data in files.items():
        parts = Path(name).parts
        if any(part in FORBIDDEN_PATH_PARTS for part in parts):
            raise ValueError('禁止打包的路径：' + name)
        if Path(name).name.startswith('.env') and not name.endswith('.example'):
            raise ValueError('禁止打包环境文件：' + name)
        if re.search(rb'-----BEGIN (?:OPENSSH |RSA |EC )?PRIVATE KEY-----|sk-[A-Za-z0-9_-]{32,}', data):
            raise ValueError('疑似密钥内容，请先检查：' + name)
    return files


def build():
    files = collect()
    files['SHA256SUMS'] = ''.join(f'{hashlib.sha256(data).hexdigest()}  {name}\n'
        for name, data in sorted(files.items())).encode()
    members = {NAME + '/' + name: body for name, body in files.items()}
    data = archive_bytes(members)
    output = ROOT / 'dist' / (NAME + '.tar.gz')
    output.parent.mkdir(exist_ok=True)
    with output.open('xb') as stream:  # Never overwrite an existing release.
        stream.write(data)
    output.with_suffix(output.suffix + '.sha256').write_text(
        hashlib.sha256(data).hexdigest() + '  ' + output.name + '\n', encoding='ascii')
    print(output, len(members), 'files')


if __name__ == '__main__':
    build()
