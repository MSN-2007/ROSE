"""run_tests.py — run the whole test suite: `python run_tests.py [pytest options]`."""
import sys
from pathlib import Path

import pytest

if __name__ == "__main__":
    sys.exit(pytest.main([str(Path(__file__).resolve().parent / "tests"), "-q", *sys.argv[1:]]))
