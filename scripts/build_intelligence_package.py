"""Whitelist export; never copy .env, logs, caches or unrelated business modules."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RELEASE = 'utide-market-intelligence-20261017-cli'


def release_files():
    files = {}
    for path in (ROOT / 'deploy/market-intelligence').rglob('*'):
        if path.is_file() and path.name not in {'.env'} and '__pycache__' not in path.parts:
            rel = path.relative_to(ROOT / 'deploy/market-intelligence').as_posix()
            if rel not in {'Dockerfile', '.dockerignore', '.env.example', 'compose.yaml',
                           'requirements.txt', 'README.md', 'VALIDATION.md',
                           'sql/001_intelligence_tables.sql', 'sql/002_runtime.sql'}:
                raise ValueError(f'Unexpected deployment file: {rel}')
            files[rel] = path.read_bytes()
    required = {'Dockerfile', '.dockerignore', '.env.example', 'compose.yaml', 'requirements.txt',
                'README.md', 'VALIDATION.md', 'sql/001_intelligence_tables.sql', 'sql/002_runtime.sql'}
    if required - set(files):
        raise ValueError(f'Missing required release files: {sorted(required - set(files))}')
    for path in (ROOT / 'app/intelligence').rglob('*.py'):
        if '__pycache__' not in path.parts:
            files[path.relative_to(ROOT).as_posix()] = path.read_bytes()
    for rel in ('app/db.py', 'app/wecom_client.py', 'app/mappings/lead_signals.py',
                'app/mappings/intelligence_runs.py', 'scripts/run_daily_intelligence.py',
                'tests/test_intelligence_package.py', 'tests/test_intelligence_package_postgres.py',
                'tests/test_intelligence_package_cli.py'):
        files[rel] = (ROOT / rel).read_bytes()
    for rel in ('scripts/backfill_linked_intelligence_runs.py',
                'scripts/audit_intelligence_runs.py', 'scripts/repair_intelligence_run_links.py',
                'tests/test_intelligence_rate_limit.py'):
        files[rel] = (ROOT / rel).read_bytes()
    for rel in ('scripts/register_intelligence_history.py', 'tests/test_intelligence_history_registry.py'):
        files[rel] = (ROOT / rel).read_bytes()
    files['UPDATE-HISTORY.md'] = (ROOT / 'docs/market-intelligence-history-update.md').read_bytes()
    files['tests/test_intelligence_scoped_sync.py'] = (ROOT / 'tests/test_intelligence_scoped_sync.py').read_bytes()
    files['UPDATE-SCOPED.md'] = (ROOT / 'docs/market-intelligence-scoped-update.md').read_bytes()
    files['UPDATE-RATE-LIMIT.md'] = (ROOT / 'docs/market-intelligence-rate-update.md').read_bytes()
    for rel in ('app/__init__.py', 'app/mappings/__init__.py', 'scripts/__init__.py'):
        # Do not bring main-project import side effects into the release.
        files[rel] = b''
    # Evaluate only the two mapping modules, not the general eight-table sync engine.
    from app.mappings.lead_signals import LEAD_SIGNAL_FIELD_MAP, LEAD_SIGNAL_FIELD_TYPES
    from app.mappings.intelligence_runs import INTELLIGENCE_RUN_FIELD_MAP, INTELLIGENCE_RUN_FIELD_TYPES
    excluded = {'customer_fit_score', 'is_new', 'is_reviewed', 'is_customer_candidate'}
    mapping = {
        'lead_signals': {c: {'id': field if c != 'market_intelligence_code' else 'f3TNvT',
                             'type': LEAD_SIGNAL_FIELD_TYPES[c]}
                         for c, field in LEAD_SIGNAL_FIELD_MAP.items() if c not in excluded},
        'intelligence_runs': {c: {'id': field, 'type': INTELLIGENCE_RUN_FIELD_TYPES[c]}
                              for c, field in INTELLIGENCE_RUN_FIELD_MAP.items()},
    }
    mapping['intelligence_runs']['run_code'] = {'id': 'fLsFcA', 'type': 'text'}
    titles = {
        'lead_signals': {
            'market_intelligence_code': '统一市场情报ID', 'product_name': '产品', 'company_name': '公司或机构',
            'signal_category': '情报类别', 'jurisdiction': '国家|地区', 'signal_source': '情报来源',
            'signal_type': '信号类型', 'source_record_id': '原始记录ID', 'study_status': 'Trial Status',
            'product_is_intervention': '产品是否为试验干预物', 'trial_has_us_location': '试验是否有美国地点',
            'lead_score': '信号分数', 'priority_level': '优先级', 'evidence': '证据', 'source_url': '来源链接'},
        'intelligence_runs': {
            'product_name': '产品', 'source_name': '数据源', 'run_started_at': '开始时间',
            'run_finished_at': '完成时间', 'records_found': '找到记录数', 'records_inserted': '新增记录数',
            'records_updated': '更新记录数', 'records_unchanged': '未变化记录数', 'run_status': '运行状态',
            'error_message': '错误信息', 'run_code': '运行编号'},
    }
    for table, fields in mapping.items():
        for column, item in fields.items():
            item['title'] = titles[table][column]
    files['field-mappings.json'] = (json.dumps(mapping, ensure_ascii=False, indent=2) + '\n').encode()
    files['MANIFEST.json'] = (json.dumps({name: hashlib.sha256(data).hexdigest()
                                        for name, data in sorted(files.items())}, indent=2) + '\n').encode()
    return files


def build(output=None):
    output = Path(output) if output else ROOT / 'dist' / (RELEASE + '.tar.gz')
    output.parent.mkdir(parents=True, exist_ok=True)
    files = release_files()
    with tarfile.open(output, 'w:gz', format=tarfile.PAX_FORMAT) as archive:
        for name, data in sorted(files.items()):
            member = tarfile.TarInfo(f'{RELEASE}/{name}')
            member.size, member.mode, member.mtime = len(data), 0o644, 1792080000
            archive.addfile(member, io.BytesIO(data))
    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    output.with_name(output.name + '.sha256').write_text(f'{digest}  {output.name}\n', encoding='ascii')
    return output, len(files), digest


if __name__ == '__main__':
    import sys
    sys.path.insert(0, str(ROOT))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output')
    args = parser.parse_args()
    path, count, checksum = build(args.output)
    print(f'Archive: {path}\nFiles: {count}\nSHA256: {checksum}')
