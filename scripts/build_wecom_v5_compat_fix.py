"""Ship only the reviewed installer compatibility fix; leave frozen r1 intact."""
import hashlib
import json
from pathlib import Path
import tarfile

from scripts.build_unified_mail_package import archive_bytes

ROOT = Path(__file__).resolve().parents[1]
NAME = 'utide-wecom-v5-compat-20261024-r1'
TARGET = 'modules/wecom_entry/tools/patch_channel.py'
INSTALL = '''import argparse,hashlib,json,shutil
from datetime import datetime,timezone
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--release-dir',required=True);p.add_argument('--apply',action='store_true');p.add_argument('--backup-root');a=p.parse_args()
base=Path(__file__).resolve().parent;m=json.loads((base/'manifest.json').read_text());target=Path(a.release_dir).resolve()/m['target'];data=(base/'patch_channel.py').read_bytes()
digest=lambda b:hashlib.sha256(b).hexdigest()
if digest(data)!=m['after']:raise SystemExit('Package checksum mismatch')
if target.is_symlink():raise SystemExit('Symlink target rejected')
current=target.read_bytes()
if digest(current)==m['after']:print('Compatibility installer already updated');raise SystemExit(0)
if digest(current)!=m['before']:raise SystemExit('Unknown installer version; stopped without modification')
compile(data,str(target),'exec')
if not a.apply:print('Compatibility fix validated; preview only');raise SystemExit(0)
if not a.backup_root:raise SystemExit('--backup-root is required')
backup=Path(a.backup_root)/('wecom-v5-installer-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f'));backup.mkdir(parents=True,mode=0o700)
shutil.copy2(target,backup/'patch_channel.py');target.write_bytes(data)
print('Installer updated only; no plugin files changed or services restarted. Backup: '+str(backup))
'''


def main():
    with tarfile.open(ROOT / 'dist/utide-mail-release-20261024-v5-r1.tar.gz') as archive:
        before = archive.extractfile('utide-mail-release-20261024-v5-r1/' + TARGET).read()
    after = (ROOT / TARGET).read_bytes()
    files = {
        'patch_channel.py': after,
        'install.py': INSTALL.encode(),
        'manifest.json': json.dumps({'target': TARGET,
            'before': hashlib.sha256(before).hexdigest(),
            'after': hashlib.sha256(after).hexdigest()}, indent=2).encode(),
        'README.md': ('# v5 channel installer compatibility\n\n'
            'Actual server v1 entry differs only by an early return disabling automatic welcomes. '
            'The reviewed digest is accepted; existing structure guards remain. Unknown changes are rejected.\n\n'
            'Apply this fix to the extracted full v5-r1 release, then run its channel/rules/skills previews. '
            'No backend rebuild is needed. This package does not apply channel patches or restart Gateway.\n'
            'Shared Gateway and formal backend compatibility still requires a coordinated maintenance plan.\n').encode(),
    }
    files['SHA256SUMS'] = ''.join(hashlib.sha256(data).hexdigest()+'  '+name+'\n'
        for name,data in sorted(files.items())).encode()
    output = ROOT / 'dist' / (NAME + '.tar.gz')
    if output.exists():
        raise SystemExit('Refusing to overwrite existing archive')
    output.write_bytes(archive_bytes({NAME+'/'+name: data for name, data in files.items()}))
    output.with_suffix(output.suffix + '.sha256').write_text(
        hashlib.sha256(output.read_bytes()).hexdigest()+'  '+output.name+'\n', encoding='utf-8')
    print(output)


if __name__ == '__main__':
    main()
