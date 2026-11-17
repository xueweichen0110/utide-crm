"""Exact source overlay for the import_file pilot. Preflight every file before any mutation."""
import argparse
import hashlib
import json
from pathlib import Path


def digest(data):
    return hashlib.sha256(data.replace(b'\r\r\n', b'\n').replace(b'\r\n', b'\n')).hexdigest()


def plan(root, package):
    manifest = json.loads((package / 'MANIFEST.json').read_text(encoding='utf-8'))
    changes = {}
    for name, item in manifest['files'].items():
        p = root / name
        source = package / 'payload' / name
        if not p.resolve().is_relative_to(root.resolve()) or p.is_symlink():
            raise ValueError('Unsafe path')
        data = source.read_bytes()
        if digest(data) != item['after']:
            raise ValueError('Payload mismatch: ' + name)
        current = digest(p.read_bytes())
        if current == item['after']:
            continue
        if current != item['before']:
            raise ValueError('Unknown source baseline: ' + name)
        compile(data, name, 'exec')
        changes[p] = data
    return changes


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', required=True)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    changes = plan(Path(args.root), Path(__file__).resolve().parent)
    if args.apply:
        for p, data in changes.items():
            p.write_bytes(data)
    print(json.dumps({'files': len(changes), 'applied': args.apply}))
