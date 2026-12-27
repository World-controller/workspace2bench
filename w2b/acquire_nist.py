"""Explicit acquisition/import of two public SRD 140 files, never automatic.

No data redistribution license is granted by this original download utility.
Read THIRD_PARTY_DATA.md and the linked NIST terms before acquiring data.
"""

import math
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

from .core import EnvironmentFault


SOURCES = (("misra1a", "Misra1a", 14), ("bennett5", "Bennett5", 154))
BASE_URL = "https://www.itl.nist.gov/div898/strd/nls/data/LINKS/DATA/"


def validate_source(text, name, count):
    if not text.startswith("NIST/ITL StRD") or not re.search(r"Dataset Name:\s*" + name + r"\b", text):
        raise EnvironmentFault("not the expected NIST source: " + name)
    try:
        rows = [tuple(float(v) for v in row.split()) for row in text[text.rfind("Data:"):].splitlines()[1:]
                if row.strip()]
        if len(rows) != count or any(len(row) != 2 or not all(math.isfinite(v) for v in row) for row in rows):
            raise ValueError("wrong observation count or nonfinite/malformed values")
        parameters = re.findall(r"^\s*b\d+\s*=\s*\S+\s+\S+\s+(\S+)", text, re.M)
        if len(parameters) != (2 if name == "Misra1a" else 3) or not all(math.isfinite(float(v)) for v in parameters):
            raise ValueError("invalid certified parameter section")
        sse = float(re.search(r"Residual Sum of Squares:\s*(\S+)", text).group(1))
        if not math.isfinite(sse) or sse <= 0:
            raise ValueError("invalid certified objective")
    except (ValueError, AttributeError) as exc:
        raise EnvironmentFault("invalid " + name + ": " + str(exc)) from exc
    return text


def acquire(destination=None, import_from=None):
    destination = Path(destination) if destination else Path(__file__).resolve().parents[1] / "materials/nist"
    targets = [destination / short / "source.dat" for short, _, _ in SOURCES]
    if any(p.exists() or p.is_symlink() for p in targets):
        raise EnvironmentFault("source cache already exists; acquisition never overwrites it")
    contents = []
    for _, name, count in SOURCES:
        try:
            if import_from is not None:
                text = (Path(import_from) / (name + ".dat")).read_text(encoding="utf-8")
            else:
                with urllib.request.urlopen(BASE_URL + name + ".dat", timeout=30) as response:
                    raw = response.read(65537)
                if len(raw) > 65536:
                    raise ValueError("source response exceeds size limit")
                text = raw.decode("utf-8")
            contents.append(validate_source(text, name, count))
        except (OSError, UnicodeError, ValueError, urllib.error.URLError) as exc:
            raise EnvironmentFault("NIST acquisition stopped: " + type(exc).__name__ +
                                   "; no login/challenge bypass or alternative mirror is attempted") from exc
    for target, text in zip(targets, contents):
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    return {"sources": 2, "observations": [14, 154], "redistribution_allowed": False}


if __name__ == "__main__":
    try:
        if len(sys.argv) > 2:
            raise EnvironmentFault("usage: python -m w2b.acquire_nist [directory-with-Misra1a.dat-and-Bennett5.dat]")
        print(acquire(import_from=sys.argv[1] if len(sys.argv) == 2 else None))
    except EnvironmentFault as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(2)
