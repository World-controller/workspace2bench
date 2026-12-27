"""Run formal regressions for AUDIT_V02.md's original counterexamples.

Original exploit steps remain in the auditor's report; tests now assert refusal.
Historical runs are never rewritten.
"""
import sys
import unittest
from pathlib import Path

if __name__ == '__main__':
    tests = unittest.defaultTestLoader.discover(str(Path(__file__).resolve().parent / 'tests'), pattern='test_v021_audit.py')
    result = unittest.TextTestRunner(verbosity=2).run(tests)
    sys.exit(0 if result.wasSuccessful() else 1)
