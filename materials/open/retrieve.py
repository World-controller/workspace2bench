"""Explicit read-only acquisition of pinned CC0 ecological observations."""
import hashlib
import json
import urllib.request
from pathlib import Path

SOURCES = {
    "penguins": {"repo": "allisonhorst/palmerpenguins", "commit": "8957207b78d6ccd1b4654a9dd9c9041b657478ab",
                 "files": {"penguins.csv": "inst/extdata/penguins.csv", "penguins_raw.csv": "inst/extdata/penguins_raw.csv",
                           "LICENSE.txt": "LICENSE.md", "UPSTREAM_README.md": "README.md", "DESCRIPTION": "DESCRIPTION"},
                 "attribution": "Horst, Hill and Gorman; Kristen Gorman and Palmer Station LTER; doi:10.5281/zenodo.3960218"},
    "portal": {"repo": "weecology/portal-teachingdb", "commit": "132ea3f43e3b6c958f80221329d37e4f7a82f0b7",
               "files": {"surveys.csv": "surveys.csv", "species.csv": "species.csv", "LICENSE.txt": "LICENSE",
                         "UPSTREAM_README.md": "README.md"},
               "attribution": "Weecology Portal Project Teaching Database; doi:10.6084/m9.figshare.1314459"}}

if __name__ == "__main__":
    root = Path(__file__).resolve().parent
    manifest = {}
    for name, source in SOURCES.items():
        target = root / name
        if target.exists():
            raise SystemExit("refusing to overwrite an acquired source")
        files = {}
        payloads = {}
        for filename, upstream in source["files"].items():
            url = "https://raw.githubusercontent.com/{}/{}/{}".format(source["repo"], source["commit"], upstream)
            with urllib.request.urlopen(url, timeout=30) as response:
                data = response.read(4_000_001)
            if len(data) > 4_000_000:
                raise SystemExit("source exceeds acquisition limit")
            payloads[filename] = data
            files[filename] = {"url": url, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
        if b"CC0 1.0 Universal" not in payloads["LICENSE.txt"]:
            raise SystemExit("expected explicit CC0 source license")
        target.mkdir()
        for filename, data in payloads.items():
            (target / filename).write_bytes(data)
        manifest[name] = {"license": "CC0-1.0", "redistribution_allowed": True,
                          "repository": "https://github.com/" + source["repo"],
                          "commit": source["commit"], "attribution": source["attribution"], "files": files}
    (root / "sources.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print({name: sum(v["bytes"] for v in source["files"].values()) for name, source in manifest.items()})
