"""Register only explicitly reviewed audit IDs. No database or CRM writes."""
import argparse
import hashlib
import json
from pathlib import Path


def main():
    from app.intelligence.history import make_registry, registry_path
    from app.intelligence.crm_sync import load_configs
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', required=True)
    parser.add_argument('--expected-sha256', required=True)
    parser.add_argument('--expected-count', required=True, type=int)
    args = parser.parse_args()
    raw = Path(args.report).read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != args.expected_sha256:
        raise ValueError('Audit checksum mismatch; no registry written')
    config = next(c for c in load_configs() if c.table == 'intelligence_runs')
    data = make_registry(json.loads(raw), config, digest)
    if data['count'] != args.expected_count:
        raise ValueError('Unexpected number of historical IDs; no registry written')
    path = registry_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if json.loads(path.read_text(encoding='utf-8')) != data:
            raise ValueError('Different registry already exists; refusing automatic expansion')
        mode = 'already_registered'
    else:
        with path.open('x', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        mode = 'registered'
    print(json.dumps(dict(mode=mode, count=data['count'], file=str(path),
                          database_writes=0, crm_writes=0), ensure_ascii=False))


if __name__ == '__main__':
    main()
