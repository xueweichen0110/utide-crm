#!/usr/bin/env python3
"""r13-9 正式部署前置检查：把正式 API 的现状拉下来，和 payload 逐文件比对。

只读，不写容器。docker cp 失败时回退 docker exec cat，并打印真实错误。

用法（在预检包目录里执行）：
    python3 prod_diff_audit.py
    python3 prod_diff_audit.py --app-root /srv/app
    python3 prod_diff_audit.py --backup /root/utide-backups/crm-r13-9-prod-pre-20261105 --show 20
"""
import argparse
import json
import subprocess
import time
from pathlib import Path

# 出现这些词的删除行，说明正式上已有、payload 里没有 → 覆盖即回退
RISK = ('similarity', '0.5', '50%', 'not kind', 'activity_update',
        'selected_rows', 'include_company_only', 'next_followup_date')


def run(*args):
    return subprocess.run(args, capture_output=True, text=True)


def fetch(container, path, dst):
    """返回 None 表示成功，否则返回错误摘要。"""
    dst.parent.mkdir(parents=True, exist_ok=True)
    got = run('docker', 'cp', '%s:%s' % (container, path), str(dst))
    if got.returncode == 0 and dst.exists() and dst.stat().st_size > 0:
        return None
    got2 = subprocess.run(['docker', 'exec', container, 'cat', path], capture_output=True)
    if got2.returncode == 0 and got2.stdout:
        dst.write_bytes(got2.stdout)
        return None
    err = (got.stderr or '').strip() or (got2.stderr or '').decode('utf-8', 'ignore').strip()
    return err.splitlines()[-1][:160] if err else 'unknown error'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--manifest', default='MANIFEST.json')
    ap.add_argument('--root', default='runtime-baseline/backend-utide-mail-test-api-1')
    ap.add_argument('--container', default='utide-mail-production-api-1')
    ap.add_argument('--app-root', default='/app', help='容器里代码根目录')
    ap.add_argument('--backup', default=None)
    ap.add_argument('--show', type=int, default=8)
    a = ap.parse_args()

    files = list(json.loads(Path(a.manifest).read_text())['backend'])
    root = Path(a.root)
    bk = Path(a.backup or '/root/utide-backups/crm-r13-9-prod-pre-' + time.strftime('%Y%m%d-%H%M%S'))
    bk.mkdir(parents=True, exist_ok=True)

    print('正式容器：%s ｜ 代码根：%s' % (a.container, a.app_root))
    print('备份目录：%s' % bk)
    print('文件数  ：%d\n' % len(files))

    risky, failed = {}, {}
    newf, missing, changed, same = [], [], [], []

    for name in files:
        src = root / name
        dst = bk / name
        path = '%s/%s' % (a.app_root.rstrip('/'), name)
        err = fetch(a.container, path, dst)
        if err:
            failed[name] = err
            print('FAIL    %-42s %s' % (name, err))
            continue
        if not src.exists():
            missing.append(name)
            print('MISSING %-42s payload 里没有，检查 MANIFEST' % name)
            continue

        d = run('diff', '-u', str(dst), str(src)).stdout
        removed = [l[1:] for l in d.splitlines() if l.startswith('-') and not l.startswith('---')]
        added = [l for l in d.splitlines() if l.startswith('+') and not l.startswith('+++')]
        if not removed and not added:
            same.append(name)
            print('same    %-42s' % name)
            continue

        changed.append(name)
        hits = [l.strip() for l in removed if any(k in l for k in RISK)]
        print('diff    %-42s +%-4d -%-4d%s'
              % (name, len(added), len(removed), '  <<< 需确认' if hits else ''))
        for line in removed[:a.show]:
            print('           - %s' % line.strip()[:140])
        if len(removed) > a.show:
            print('           … 另有 %d 条删除行' % (len(removed) - a.show))
        if hits:
            risky[name] = hits

    print('\n===== 汇总 =====')
    print('未变：%d ｜ 有差异：%d ｜ 采集失败：%d ｜ 缺 payload：%d'
          % (len(same), len(changed), len(failed), len(missing)))

    if failed:
        print('\n采集失败的文件（先解决路径/容器名，别继续往下）：')
        for name, err in failed.items():
            print('  %-42s %s' % (name, err))
        print('\n排查：docker exec %s ls -d %s %s/app 2>&1'
              % (a.container, a.app_root, a.app_root))
        print('      docker exec %s find / -maxdepth 5 -name operations.py -path "*crm*" 2>/dev/null'
              % a.container)

    if risky:
        print('\n高风险删除行（正式已有、payload 里没有的内容）：')
        for name, hits in risky.items():
            print('  %s' % name)
            for line in hits[:6]:
                print('     - %s' % line[:140])
        print('\n结论：不要直接覆盖。先把这些行合回 payload，或改为按函数级补丁部署。')
    elif changed and not failed:
        print('\n结论：无高风险删除行，可以按文件覆盖。逐条确认上表 - 都是预期的旧版本差异。')
    elif not failed and not changed:
        print('\n结论：正式与 payload 完全一致，可能已经发过。')

    print('\n正式现状备份：%s（回滚用）' % bk)
    return 0 if not failed else 2


if __name__ == '__main__':
    raise SystemExit(main())
