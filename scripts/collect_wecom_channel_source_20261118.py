"""Re-run verified source discovery with the actual npm plugin root first."""
import base64
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import tarfile


def main():
    os.umask(0o077)
    previous = Path('/root/utide-releases/collect_mail_merge_baseline_20261118.py')
    assert hashlib.sha256(previous.read_bytes()).hexdigest() == '34737d4d5cb4da9e171b0249e9da5f3f9206438a899206781de5411709d4ec3b'
    code = runpy.run_path(str(previous))['GATEWAY']
    anchor = "for(const root of ['/app/extensions'"
    assert code.count(anchor) == 1
    code = code.replace(anchor, "for(const root of ['/root/.openclaw/npm'", 1)
    result = subprocess.run(['docker','exec','-i','openclaw_20260312','node','--input-type=module','-'],
                            input=code, text=True, capture_output=True, timeout=65)
    assert result.returncode == 0, 'Source discovery failed; raw output suppressed'
    value = json.loads(result.stdout)
    out = Path('/root/utide-releases') / ('wecom-channel-source-' + datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S'))
    out.mkdir(mode=0o700)
    mapping = {}
    for n, (name, item) in enumerate(sorted(value['files'].items())):
        data = base64.b64decode(item['base64'])
        assert hashlib.sha256(data).hexdigest() == item['sha256']
        local = str(n).zfill(3) + '-' + Path(name).name
        (out / local).write_bytes(data)
        mapping[name] = {'file':local,'sha256':item['sha256']}
    (out / 'PATHS.json').write_text(json.dumps(mapping, ensure_ascii=False, indent=2))
    print('SOURCE_FILES=', len(mapping), 'SCAN_TRUNCATED=', value['truncated'])
    for path in mapping:
        if '/.openclaw/npm/' in path:
            print('CHANNEL_SOURCE=', path)
    assert any('/.openclaw/npm/' in path for path in mapping), 'No actual channel source found; do not treat as ready'
    archive_path = Path(str(out) + '.tar.gz')
    with tarfile.open(archive_path, 'w:gz') as archive:
        archive.add(out, arcname=out.name)
    digest = hashlib.sha256(archive_path.read_bytes()).hexdigest()
    Path(str(archive_path)+'.sha256').write_text(digest+'  '+archive_path.name+'\n')
    print('PACKAGE='+str(archive_path))
    print('SHA256='+digest)
    print('No service, configuration or data changed')


if __name__ == '__main__':
    main()
