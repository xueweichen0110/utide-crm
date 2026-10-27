"""Build an allowlisted source-only patch; never include credentials or state."""
import hashlib
import io
import json
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def build():
    names = ('app/intelligence/cli_reader.py', 'app/intelligence/crm_sync.py',
             'scripts/backfill_linked_intelligence_runs.py', 'tests/test_intelligence_rate_limit.py')
    files = {name: (ROOT / name).read_bytes() for name in names}
    files['UPDATE-RATE-LIMIT.md'] = (ROOT / 'docs/market-intelligence-rate-update.md').read_bytes()
    files['RATE-FIX-MANIFEST.json'] = json.dumps({
        name: hashlib.sha256(data).hexdigest() for name, data in files.items()
    }, indent=2).encode()
    target = ROOT / 'dist/market-intelligence-rate-fix-20261017.tar.gz'
    with tarfile.open(target, 'w:gz') as archive:
        for name, data in sorted(files.items()):
            info = tarfile.TarInfo('market-intelligence-rate-fix-20261017/' + name)
            info.size, info.mode = len(data), 0o644
            archive.addfile(info, io.BytesIO(data))
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    target.with_name(target.name + '.sha256').write_text(digest + '  ' + target.name + '\n', encoding='ascii')
    print(json.dumps(dict(file=str(target), files=len(files), sha256=digest)))


if __name__ == '__main__':
    build()
