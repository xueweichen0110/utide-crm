#!/usr/bin/env python3
"""只读采集运行环境基线（在服务器上执行，不修改服务、配置、数据库或邮箱）。

采集内容：
- 容器与镜像身份：标签、镜像 ID、RepoDigests、启动命令、工作目录、挂载、网络。
- 运行容器实际源码指纹：容器内文件逐一 SHA256（不是镜像标签推断）。
- 镜像内源码指纹：可用 `docker run --entrypoint python` 以无网络方式读取同一批文件。
- `docker diff` 中 /app 范围内的变更（判断运行热修是否存在）。
- 非敏感配置白名单值；敏感项只记录“是否配置”，绝不输出值。
- 可选：数据库名称、public 表数量、已知版本表是否存在（只读 SQL，不读取业务数据）。

用法示例（先核对容器名，再执行）：
    python3 collect_runtime_baseline.py --label test \
        --container api=utide-mail-test-api-1 \
        --container idle=utide-mail-test-idle-1 \
        --container gateway=openclaw_20260312 \
        --plugin-path /root/.openclaw/extensions/utide-crm-tools

    python3 collect_runtime_baseline.py --label production ... --container db=pg_container --db

产物：`--out-root` 下 `runtime-baseline-<label>-<UTC时间>/`，含 baseline.json、
source-manifest.json、image-source-manifest.json（若镜像可读取）、SHA256SUMS。

安全边界：不读取 .env 文件内容；不打印任何密钥、授权码、令牌、客户数据；不执行写操作。
"""
import argparse
import hashlib
import json
import subprocess
import sys
import tarfile
from datetime import datetime, timezone
from pathlib import Path

# 允许记录实际值的非敏感配置；其余仅记录是否配置。
VALUE_KEYS = {
    'DB_NAME', 'PRODUCTION_DB_NAME', 'DB_PORT', 'DB_CONNECT_TIMEOUT',
    'POSTGRES_DB', 'UTIDE_PG_DATABASE', 'PGDATABASE',
    'UTIDE_MAIL_MAX_USERS', 'UTIDE_MAIL_SEND_ENABLED', 'UTIDE_MAIL_SEND_INTERVAL_SECONDS',
    'UTIDE_MAIL_PILOT_USERS', 'UTIDE_RESEARCH_SEARCH_LIMIT', 'UTIDE_RESEARCH_PAGE_LIMIT',
    'UTIDE_RESEARCH_RENDER_LIMIT', 'SCHEDULER_TIMEZONE', 'CRM_SYNC_INTERVAL_SECONDS',
    'MARKET_INTELLIGENCE_HOURS', 'WECOM_EMAIL_MONITOR_INTERVAL_MINUTES',
    'UTIDE_GUARD_SHADOW_LOG', 'UTIDE_DOCUMENT_SERVICE_URL',
}
SENSITIVE_HINTS = ('PASSWORD', 'SECRET', 'TOKEN', 'KEY', 'DSN', 'ACCOUNT', 'JSON', 'WEBHOOK', 'APP_PASSWORD')

SOURCE_DIRS = ('app', 'scripts', 'modules', 'sql', 'database', 'tests')
HASH_CODE = r'''
import hashlib, json, os, sys
roots = [r for r in sys.argv[1].split(',') if r]
base = '/app'
found = {}
for root in roots:
    top = os.path.join(base, root)
    for current, dirs, files in os.walk(top):
        dirs[:] = sorted(d for d in dirs if d not in ('__pycache__', '.git'))
        for name in sorted(files):
            path = os.path.join(current, name)
            if os.path.islink(path) or not os.path.isfile(path):
                continue
            rel = os.path.relpath(path, base)
            try:
                digest = hashlib.sha256(open(path, 'rb').read()).hexdigest()
            except OSError as error:
                found[rel] = {'error': type(error).__name__}
                continue
            found[rel] = {'sha256': digest, 'size': os.path.getsize(path)}
            if len(found) >= 20000:
                print(json.dumps({'truncated': True, 'files': found}, sort_keys=True))
                sys.exit(0)
print(json.dumps({'truncated': False, 'files': found}, sort_keys=True))
'''

TABLE_SQL = ("SELECT count(*) FROM information_schema.tables "
             "WHERE table_schema='public' AND table_type='BASE TABLE'")
VERSION_SQL = ("SELECT to_regclass('public.utide_research_schema_versions') IS NOT NULL, "
               "to_regclass('public.mail_pilot_actions') IS NOT NULL, "
               "to_regclass('public.mail_batches') IS NOT NULL, "
               "to_regclass('public.mail_send_actions') IS NOT NULL, "
               "to_regclass('public.crm_operation_previews') IS NOT NULL")


def run(args, *, check=False):
    try:
        done = subprocess.run(args, capture_output=True, check=False)
    except OSError as error:
        return {'error': str(error), 'args': args[:2]}
    if check and done.returncode:
        raise SystemExit('命令失败，停止采集：%s %s' % (args[:2], done.stderr.decode('utf-8', 'ignore')[:200]))
    return {'returncode': done.returncode, 'stdout': done.stdout, 'stderr': done.stderr}


def json_run(args):
    got = run(args)
    if got.get('returncode'):
        return {'error': got.get('stderr', b'').decode('utf-8', 'ignore')[:300]}
    try:
        return json.loads(got['stdout'].decode('utf-8'))
    except ValueError as error:
        return {'error': 'invalid json: ' + str(error)}


def container_inspect(name):
    data = json_run(['docker', 'inspect', name])
    if isinstance(data, dict):
        return {'name': name, 'error': data.get('error')}
    info = data[0]
    config = info.get('Config') or {}
    host = info.get('HostConfig') or {}
    env = {}
    for entry in config.get('Env') or []:
        if '=' not in entry:
            continue
        key, value = entry.split('=', 1)
        sensitive = any(hint in key for hint in SENSITIVE_HINTS)
        if key in VALUE_KEYS and not sensitive:
            env[key] = value
        else:
            env[key] = {'configured': bool(value), 'sensitive': sensitive}
    image_id = info.get('Image')
    image = json_run(['docker', 'image', 'inspect', image_id]) if image_id else {'error': 'missing image id'}
    image_info = image[0] if isinstance(image, list) and image else {}
    return {
        'name': name, 'id': info.get('Id'), 'image': image_id,
        'image_tags': image_info.get('RepoTags'), 'image_digests': image_info.get('RepoDigests'),
        'image_created': image_info.get('Created'),
        'created': info.get('Created'), 'state': (info.get('State') or {}).get('Status'),
        'restart_policy': (host.get('RestartPolicy') or {}).get('Name'),
        'entrypoint': config.get('Entrypoint'), 'cmd': config.get('Cmd'),
        'working_dir': config.get('WorkingDir'),
        'mounts': [{'destination': m.get('Destination'), 'type': m.get('Type'), 'rw': m.get('RW'),
                    'source_kind': 'volume' if m.get('Type') == 'volume' else 'bind'} for m in info.get('Mounts') or []],
        'networks': sorted((info.get('NetworkSettings') or {}).get('Networks', {}).keys()),
        'labels': {k: v for k, v in (config.get('Labels') or {}).items()
                   if k in ('com.docker.compose.project', 'com.docker.compose.service',
                            'com.docker.compose.image', 'org.opencontainers.image.version')},
        'env_whitelist': env,
    }


def _parse_shell_manifest(text):
    files = {}
    for line in text.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) != 2 or len(parts[0]) != 64:
            continue
        files[parts[1].lstrip('./')] = {'sha256': parts[0], 'size': None}
    return {'truncated': False, 'method': 'sha256sum', 'files': files}


def _shell_hash_command(roots):
    chain = []
    for root in roots:
        chain.append('[ -d "%s" ] && find "%s" -type f ! -path "*/__pycache__/*" '
                     '! -path "*/.git/*" ! -path "*/node_modules/*" -print0 | xargs -0 -r sha256sum'
                     % (root, root))
    return ' ; '.join(chain) if chain else 'true'


def source_manifest(name, roots=SOURCE_DIRS):
    got = run(['docker', 'exec', name, 'python', '-c', HASH_CODE, ','.join(roots)])
    if not got.get('returncode'):
        try:
            return json.loads(got['stdout'].decode('utf-8'))
        except ValueError:
            pass
    # 共享 Gateway 等镜像可能没有 python：退回容器内 sha256sum（只读）。
    shell = run(['docker', 'exec', name, 'sh', '-c', 'cd /app && ' + _shell_hash_command(roots)])
    if shell.get('returncode'):
        return {'error': (got.get('stderr') or b'').decode('utf-8', 'ignore')[:300]}
    return _parse_shell_manifest(shell['stdout'].decode('utf-8', 'ignore'))


def image_source_manifest(image_id, roots=SOURCE_DIRS):
    """只用无网络、无挂载的临时容器读取镜像内源码；不写容器。"""
    got = run(['docker', 'run', '--rm', '--pull=never', '--network', 'none',
               '--entrypoint', 'python', image_id, '-c', HASH_CODE, ','.join(roots)])
    if not got.get('returncode'):
        try:
            return json.loads(got['stdout'].decode('utf-8'))
        except ValueError:
            pass
    shell = run(['docker', 'run', '--rm', '--pull=never', '--network', 'none',
                 '--entrypoint', 'sh', image_id, '-c', 'cd /app && ' + _shell_hash_command(roots)])
    if shell.get('returncode'):
        return {'error': (got.get('stderr') or b'').decode('utf-8', 'ignore')[:300]}
    return _parse_shell_manifest(shell['stdout'].decode('utf-8', 'ignore'))


def plugin_manifest(container, path):
    code = ('import hashlib,json,os,sys\n'
            'base=sys.argv[1];found={}\n'
            'for cur,dirs,files in os.walk(base):\n'
            ' dirs[:]=sorted(d for d in dirs if d not in ("node_modules",".git"))\n'
            ' for n in sorted(files):\n'
            '  p=os.path.join(cur,n)\n'
            '  if os.path.islink(p) or not os.path.isfile(p):continue\n'
            '  rel=os.path.relpath(p,base)\n'
            '  found[rel]={"sha256":hashlib.sha256(open(p,"rb").read()).hexdigest(),"size":os.path.getsize(p)}\n'
            'print(json.dumps(found,sort_keys=True))\n')
    got = run(['docker', 'exec', container, 'python', '-c', code, path])
    if not got.get('returncode'):
        try:
            return json.loads(got['stdout'].decode('utf-8'))
        except ValueError:
            pass
    shell = run(['docker', 'exec', container, 'sh', '-c',
                 'cd "%s" && find . -type f ! -path "*/node_modules/*" ! -path "*/.git/*" '
                 '-print0 | xargs -0 -r sha256sum' % path])
    if shell.get('returncode'):
        return {'error': (got.get('stderr') or b'').decode('utf-8', 'ignore')[:300]}
    return _parse_shell_manifest(shell['stdout'].decode('utf-8', 'ignore'))


def db_probe(container, db_name=None):
    out = {}
    for label, sql in (('public_tables', TABLE_SQL), ('known_tables', VERSION_SQL)):
        if db_name:
            command = ['docker', 'exec', container, 'sh', '-c',
                       'psql -U "$POSTGRES_USER" -d "$2" -At -c "$1"', '_', sql, db_name]
        else:
            command = ['docker', 'exec', container, 'sh', '-c',
                       'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At -c "$1"', '_', sql]
        got = run(command)
        out[label] = (got.get('stdout') or b'').decode('utf-8', 'ignore').strip() if not got.get('returncode') \
            else {'error': (got.get('stderr') or b'').decode('utf-8', 'ignore')[:200]}
    if db_name:
        out['db_name'] = db_name
    return out


def filtered_diff(container):
    got = run(['docker', 'diff', container])
    if got.get('returncode'):
        return {'error': (got.get('stderr') or b'').decode('utf-8', 'ignore')[:200]}
    lines = [line for line in got['stdout'].decode('utf-8', 'ignore').splitlines()
             if len(line) > 2 and any(line[2:] == '/' + root or line[2:].startswith('/' + root + '/')
                                      for root in SOURCE_DIRS)]
    return lines


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--label', required=True, help='环境标签，例如 test / production')
    parser.add_argument('--container', action='append', default=[], metavar='ROLE=NAME')
    parser.add_argument('--plugin-path', action='append', default=[],
                        help='共享 Gateway 内插件实际安装目录，可重复传入多个')
    parser.add_argument('--plugin-container', default=None, help='安装插件的容器；默认取 role=gateway')
    parser.add_argument('--db-container', default=None)
    parser.add_argument('--db-name', default=None,
                        help='目标数据库名；缺省用容器 POSTGRES_DB。API 使用独立库时必须显式指定')
    parser.add_argument('--db', action='store_true', help='对 --db-container 执行只读表探测')
    parser.add_argument('--out-root', default='/root/utide-baselines')
    args = parser.parse_args()

    containers = {}
    for item in args.container:
        if '=' not in item:
            raise SystemExit('--container 需为 ROLE=NAME')
        role, name = item.split('=', 1)
        containers[role] = name
    plugin_container = args.plugin_container or containers.get('gateway')

    out = Path(args.out_root) / ('runtime-baseline-' + args.label + '-' +
                                 datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S'))
    out.mkdir(parents=True, exist_ok=False)
    report = {'label': args.label, 'collected_at': datetime.now(timezone.utc).isoformat(),
              'read_only': True, 'containers': {}, 'notes': [
                  '源码指纹来自运行容器实际文件，不依据镜像标签推断。',
                  '敏感配置只记录是否配置，不记录值。',
                  '本采集不修改服务、配置、数据库或邮箱。']}

    for role, name in containers.items():
        info = container_inspect(name)
        if 'error' not in info:
            info['source_manifest'] = source_manifest(name)
            info['source_manifest_vs_image'] = None
            info['app_docker_diff'] = filtered_diff(name)
            if info.get('image'):
                image_files = image_source_manifest(info['image'])
                info['image_source_manifest'] = image_files
                if 'files' in image_files and 'files' in (info['source_manifest'] or {}):
                    live = info['source_manifest']['files']
                    image = image_files['files']
                    changed = sorted(path for path in live
                                     if path not in image or image[path].get('sha256') != live[path].get('sha256'))
                    info['source_manifest_vs_image'] = {'changed': changed, 'live_files': len(live),
                                                        'image_files': len(image)}
        report['containers'][role] = info

    if args.plugin_path and plugin_container:
        report['plugins'] = [{'container': plugin_container, 'path': path,
                              'files': plugin_manifest(plugin_container, path)}
                             for path in args.plugin_path]
    if args.db and args.db_container:
        report['database'] = {'container': args.db_container,
                              'probe': db_probe(args.db_container, args.db_name)}

    (out / 'baseline.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    manifest = {role: info.get('source_manifest') for role, info in report['containers'].items()}
    (out / 'source-manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')

    with tarfile.open(out.with_suffix('.tar.gz'), 'w:gz') as archive:
        archive.add(out, arcname=out.name)
    package = out.with_suffix('.tar.gz')
    digest = hashlib.sha256(package.read_bytes()).hexdigest()
    (package.parent / (package.name + '.sha256')).write_text(digest + '  ' + package.name + '\n', encoding='utf-8')

    print('采集完成（只读）。')
    print('基线包：', package)
    print('校验文件：', str(package) + '.sha256')
    print('SHA256：', digest)
    print('未修改服务、配置、数据库或邮箱；未重启任何容器。')


if __name__ == '__main__':
    sys.exit(main())
