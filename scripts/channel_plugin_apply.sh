#!/bin/sh
# Overlay the review-verified files listed in MANIFEST.json onto the running OpenClaw container.
set -eu
C=openclaw_20260312
HERE=$(cd "$(dirname "$0")" && pwd)
MODE=${1:---check}
python3 - "$HERE" "$MODE" <<'PY'
import hashlib, json, shutil, subprocess, sys
from pathlib import Path

here = Path(sys.argv[1])
manifest = json.loads((here / 'MANIFEST.json').read_text())
archive = Path('/tmp/' + manifest.get('release', 'utide-channel-plugin-20261107-r1'))


def once(path, digest):
    out = subprocess.run(['docker', 'exec', 'openclaw_20260312', 'sha256sum', path],
                         capture_output=True, text=True, check=True).stdout
    if out.split()[0] != digest:
        raise SystemExit('baseline mismatch: %s -> %s' % (path, out.split()[0]))


for name, item in manifest['files'].items():
    root = item['kind'] == 'channel' and manifest['channel_dir'] or manifest['plugin_dir']
    once('%s/%s' % (root, item['server']), item['before'])

mode = sys.argv[2] if len(sys.argv) > 2 else '--check'
print('baseline=ok files=%d mode=%s' % (len(manifest['files']), mode))
if mode != '--install':
    raise SystemExit(0)

subprocess.run(['docker', 'exec', 'openclaw_20260312', 'mkdir', '-p', str(archive)], check=True)
for name in manifest['files']:
    subprocess.run(['docker', 'cp', str(here / 'payload' / name), 'openclaw_20260312:%s/%s' % (archive, name)], check=True)
for name, item in manifest['files'].items():
    root = item['kind'] == 'channel' and manifest['channel_dir'] or manifest['plugin_dir']
    target = '%s/%s' % (root, item['server'])
    subprocess.run(['docker', 'exec', 'openclaw_20260312', 'cp', '%s/%s' % (archive, name), target], check=True)
    after = subprocess.run(['docker', 'exec', 'openclaw_20260312', 'sha256sum', target],
                           capture_output=True, text=True, check=True).stdout.split()[0]
    if after != item['after']:
        raise SystemExit('after mismatch: ' + target)
    print('installed ' + target)
print('All %d files installed. Restart the gateway, then run the two-agent acceptance.'
      % len(manifest['files']))
PY
exit $?
