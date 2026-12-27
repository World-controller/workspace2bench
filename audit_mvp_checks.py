"""Post-fix checks for the original audit's two P1 reproducers.

The original failure mechanisms are preserved in AUDIT_MVP.md. The reproducer
cases now assert refusal in tests/test_audit_regressions.py. Uses temporary
directories; does not alter shipped materials or historical runs.
"""

import sys
import unittest
from pathlib import Path


def main():
    tests = unittest.defaultTestLoader.discover(
        str(Path(__file__).resolve().parent / "tests"), pattern="test_audit_regressions.py")
    result = unittest.TextTestRunner(verbosity=2).run(tests)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
