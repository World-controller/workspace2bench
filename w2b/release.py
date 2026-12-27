"""Create a code-only release with an explicit allowlist, excluding NIST data."""

import sys
import zipfile
from pathlib import Path

from .core import EnvironmentFault, _no_links


INCLUDE = ("w2b", "tests", "materials/temperature", "materials/force", "materials/generate.py",
           "materials/nist/README.md", "LICENSE", "README.md", "THIRD_PARTY_DATA.md",
           "docs", "V02_REPORT.md", "audit_mvp_checks.py", "audit_v02_checks.py", ".gitignore")


def package(destination):
    root = Path(__file__).resolve().parents[1]
    destination = Path(destination)
    if destination.exists() or destination.is_symlink():
        raise EnvironmentFault("release destination already exists")
    files = []
    for entry in INCLUDE:
        source = root / entry
        if not source.exists():
            raise EnvironmentFault("required release entry missing: " + entry)
        _no_links(source)
        for path in sorted(source.rglob("*")) if source.is_dir() else [source]:
            if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc":
                files.append(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, "x", zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            archive.write(path, str(path.relative_to(root)))
    return {"files": len(files), "policy": "code and original synthetic fixtures only; no NIST observations or run archives"}


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python -m w2b.release NEW_ZIP_PATH")
    print(package(sys.argv[1]))
