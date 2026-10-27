"""Allowlisted source patch for the explicit historical run registry."""
import hashlib
import io
import json
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def build():
    names = ('app/intelligence/history.py', 'app/intelligence/runtime.py',
             'app/intelligence/crm_sync.py', 'app/intelligence/cli_reader.py',
             'scripts/register_intelligence_history.py',
             'tests/test_intelligence_history_registry.py', 'tests/test_intelligence_rate_limit.py')
    files = {name: (ROOT / name).read_bytes() for name in names}
    files['UPDATE-HISTORY.md'] = (ROOT / 'docs/market-intelligence-history-update.md').read_bytes()
    files['HISTORY-FIX-MANIFEST.json'] = json.dumps({
        name: hashlib.sha256(data).hexdigest() for name, data in files.items()
    }, indent=2).encode()
    target = ROOT / 'dist/market-intelligence-history-fix-20261019.tar.gz'
    with tarfile.open(target, 'w:gz') as archive:
        for name, data in sorted(files.items()):
            info = tarfile.TarInfo('market-intelligence-history-fix-20261019/' + name)
            info.size, info.mode = len(data), 0o644
            archive.addfile(info, io.BytesIO(data))
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    target.with_name(target.name + '.sha256').write_text(digest + '  ' + target.name + '\n', encoding='ascii')
    print(json.dumps(dict(file=str(target), files=len(files), sha256=digest)))


if __name__ == '__main__':
    build()
