import sys
import unittest
from pathlib import Path

sys.path[:0] = [str(Path(__file__).parent), '/app']
names = [
    'tests.test_mail_batch_import',
    'tests.test_mail_batch',
    'tests.test_document_files',
    'tests.test_mail_draft_merge',
    'tests.test_document_batch_boundaries',
    'tests.test_guard_failure_reproductions',
]
suite = unittest.defaultTestLoader.loadTestsFromNames(names)
result = unittest.TextTestRunner(verbosity=1).run(suite)
sys.exit(not result.wasSuccessful())
