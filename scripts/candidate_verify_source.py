"""在候选/回滚镜像内校验 /app 源码与预期 MANIFEST 完全一致。

用法：python candidate_verify_source.py /app /opt/candidate/expected-source-manifest.json
仅读取文件，不修改任何内容；缺失、额外或哈希不一致都以非零退出。
"""
import hashlib
import json
import sys
from pathlib import Path


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def expected_hashes(manifest_path):
    data = json.loads(Path(manifest_path).read_text(encoding='utf-8'))
    files = data.get('files', data)
    return {path: (value['sha256'] if isinstance(value, dict) else value)
            for path, value in files.items()}


def main(root, manifest_path):
    expected = expected_hashes(manifest_path)
    roots = sorted({path.split('/', 1)[0] for path in expected})
    actual = {}
    for top in roots:
        base = Path(root) / top
        if not base.is_dir():
            print('FAIL missing source directory:', top)
            return 1
        for path in base.rglob('*'):
            if not path.is_file() or '__pycache__' in path.parts:
                continue
            actual[path.relative_to(root).as_posix()] = sha256(path)
    missing = sorted(set(expected) - set(actual))
    extra = sorted(set(actual) - set(expected))
    changed = sorted(path for path in set(expected) & set(actual) if expected[path] != actual[path])
    if missing or extra or changed:
        print('FAIL source manifest mismatch')
        for label, items in (('missing', missing), ('extra', extra), ('changed', changed)):
            for path in items[:50]:
                print(' ', label, path)
        return 1
    print('OK source manifest: %d files match' % len(expected))
    return 0


if __name__ == '__main__':
    if len(sys.argv) != 3:
        raise SystemExit('usage: candidate_verify_source.py ROOT MANIFEST')
    sys.exit(main(sys.argv[1], sys.argv[2]))
