"""Run the deployed business contract; build/archive tests belong to the source checkout."""
import argparse
import json
import os
from pathlib import Path
import sys
import unittest


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--postgres',action='store_true',help='Explicit isolated *_test/*_dev PostgreSQL integration only')
    args=p.parse_args()
    root=Path(__file__).resolve().parent
    manifest=json.loads((root/'RUNTIME_TESTS.json').read_text(encoding='utf-8'))
    missing=[name for name in manifest['required_files'] if not (root/name).is_file()]
    if missing:raise SystemExit('Runtime test resources missing: '+', '.join(missing))
    if not args.postgres:os.environ['UTIDE_ALLOW_DB_TESTS']='0'
    sys.path.insert(0,str(root))
    sys.path.insert(1,str(root/'tests'))
    suite=unittest.TestLoader().loadTestsFromNames(manifest['modules'])
    result=unittest.TextTestRunner(verbosity=1).run(suite)
    print(json.dumps({'suite':'mail_runtime','tests_run':result.testsRun,'skipped':len(result.skipped),
        'errors':len(result.errors),'failures':len(result.failures),'success':result.wasSuccessful()}))
    return 0 if result.wasSuccessful() else 1


if __name__=='__main__':raise SystemExit(main())
