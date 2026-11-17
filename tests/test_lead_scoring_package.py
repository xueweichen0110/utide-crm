"""Run the standalone lead_scoring package tests from the repository suite.

The package keeps its own tests so it stays self-contained when copied to
another project. This module only wires them into ``discover -s tests`` so CI
covers them without duplicating assertions.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def load_tests(loader, standard_tests, pattern):
    package_tests = ROOT / "lead_scoring" / "tests"
    return loader.discover(
        start_dir=str(package_tests),
        pattern="test_*.py",
        top_level_dir=str(ROOT),
    )


if __name__ == "__main__":
    unittest.main()
