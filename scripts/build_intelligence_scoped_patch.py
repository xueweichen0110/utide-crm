"""Allowlisted patch for per-collection synchronization; no credentials/state."""
import hashlib
import io
import json
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def build():
    names = ('app/intelligence/scopes.py', 'app/intelligence/scoped_writer.py',
             'app/intelligence/runtime.py', 'app/intelligence/crm_sync.py',
             'app/intelligence/cli_reader.py', 'app/intelligence/history.py',
             'tests/test_intelligence_scoped_sync.py', 'tests/test_intelligence_rate_limit.py')
    files = {n: (ROOT / n).read_bytes() for n in names}
    files['UPDATE-SCOPED.md'] = (ROOT / 'docs/market-intelligence-scoped-update.md').read_bytes()
    files['SCOPED-FIX-MANIFEST.json'] = json.dumps({
        n: hashlib.sha256(b).hexdigest() for n, b in files.items()}, indent=2).encode()
    path = ROOT / 'dist/market-intelligence-scoped-fix-20261020.tar.gz'
    with tarfile.open(path, 'w:gz') as archive:
        for name, data in sorted(files.items()):
            info = tarfile.TarInfo('market-intelligence-scoped-fix-20261020/' + name)
            info.size, info.mode = len(data), 0o644
            archive.addfile(info, io.BytesIO(data))
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    path.with_name(path.name + '.sha256').write_text(digest + '  ' + path.name + '\n', encoding='ascii')
    print(json.dumps(dict(file=str(path), files=len(files), sha256=digest)))


if __name__ == '__main__':
    build()
