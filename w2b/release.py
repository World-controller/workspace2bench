"""Create a code-only release with an explicit allowlist, excluding NIST data."""

import sys
import tempfile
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


def package_cc0(destination):
    """Regenerate task packs from pinned CC0 inputs instead of copying run trees."""
    from .core import build, read_json
    from .ecology import SOURCE_FILES, prepare_materials
    root = Path(__file__).resolve().parents[1]
    destination = Path(destination)
    if destination.exists() or destination.is_symlink():
        raise EnvironmentFault("release destination already exists")
    with tempfile.TemporaryDirectory(prefix="w2b-open-release-") as temporary:
        temporary = Path(temporary)
        manifest = prepare_materials(temporary / "materials")
        base = temporary / "base-code.zip"
        package(base)
        files = {"materials/open/retrieve.py", "materials/open/sources.json", "V03_REPORT.md"}
        for name, filenames in SOURCE_FILES.items():
            files.update("materials/open/" + name + "/" + filename for filename in filenames)
        for filename in files:
            _no_links(root / filename)
            if not (root / filename).is_file():
                raise EnvironmentFault("release entry missing: " + filename)
        for item in manifest:
            build(temporary / "materials" / item["material"], temporary / "tasks" / item["material"])
        destination.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(destination, "x", zipfile.ZIP_DEFLATED) as output, zipfile.ZipFile(base) as original:
            for name in original.namelist():
                output.writestr(name, original.read(name))
            for name in sorted(files):
                output.write(root / name, name)
            for path in sorted((temporary / "tasks").rglob("*")):
                if path.is_file():
                    output.write(path, str(path.relative_to(temporary)))
            count = len(output.namelist())
    return {"files": count, "tasks": len(manifest), "upstream_projects": 2,
            "policy": "Apache-2.0 code and CC0 observations/task packs; no NIST sources or run archives"}


def package_v04(destination):
    """Explicit data allowlist and regenerated nine-task packs; no run trees."""
    from .core import build
    from .geophysical import FILES, prepare_materials, source_manifest
    root = Path(__file__).resolve().parents[1]
    destination = Path(destination)
    if destination.exists() or destination.is_symlink():
        raise EnvironmentFault("release destination already exists")
    source_manifest()
    extras = {"V04_REPORT.md", "materials/geophysical/sources.json", "materials/geophysical/retrieve.py"}
    extras.update("materials/geophysical/" + name for name in FILES)
    for name in extras:
        _no_links(root / name)
        if not (root / name).is_file():
            raise EnvironmentFault("required v04 release entry missing: " + name)
    with tempfile.TemporaryDirectory(prefix="w2b-v04-release-") as tmp:
        tmp = Path(tmp)
        package_cc0(tmp / "base.zip")
        manifest = prepare_materials(tmp / "materials")
        for row in manifest:
            build(tmp / "materials" / row["material"], tmp / "tasks" / row["material"])
        destination.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(tmp / "base.zip") as base, zipfile.ZipFile(destination, "x", zipfile.ZIP_DEFLATED) as out:
            for name in base.namelist():
                out.writestr(name, base.read(name))
            for name in sorted(extras):
                out.write(root / name, name)
            for path in sorted((tmp / "tasks").rglob("*")):
                if path.is_file():
                    out.write(path, str(path.relative_to(tmp)))
            count = len(out.namelist())
    return {"files": count, "tasks": 9, "scenarios": 3,
            "policy": "Apache-2.0 code, CC0 and USGS public-domain observations; no NIST sources, keys or run archives"}


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--with-v04":
        print(package_v04(sys.argv[2]))
    elif len(sys.argv) == 3 and sys.argv[1] == "--with-cc0":
        print(package_cc0(sys.argv[2]))
    elif len(sys.argv) == 2:
        print(package(sys.argv[1]))
    else:
        raise SystemExit("usage: python -m w2b.release [--with-cc0|--with-v04] NEW_ZIP_PATH")
