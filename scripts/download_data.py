"""Download the battery datasets and check them against configs/data_manifest.json.

python scripts/download_data.py --data-dir data [--only lg oxford panasonic] [--verify-only]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while block := f.read(1 << 20):
            h.update(block)
    return h.hexdigest()


def fetch(url: str, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    request = urllib.request.Request(url, headers={"User-Agent": "python-urllib"})
    with urllib.request.urlopen(request, timeout=60) as r, part.open("wb") as f:
        shutil.copyfileobj(r, f, 1 << 20)
    part.replace(path)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", type=Path, default=ROOT / "data")
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--verify-only", action="store_true")
    a = ap.parse_args()
    manifest = json.loads((ROOT / "configs" / "data_manifest.json").read_text())
    for name, d in manifest.items():
        if a.only and name not in a.only:
            continue
        print(f"{name}: {d['title']}, licence {d['licence']}")
        files = {d["file"]: d} if "file" in d else json.loads((ROOT / "configs" / d["files"]).read_text())
        for file, want in files.items():
            path = a.data_dir / name / file
            if not path.exists():
                if a.verify_only:
                    raise SystemExit(f"{path} is missing")
                fetch(d["url"].format(id=want.get("id")), path)
            if path.stat().st_size != want["bytes"] or sha256(path) != want["sha256"]:
                raise SystemExit(
                    f"{path}: size or SHA-256 differs from the manifest. Delete the file and download it again."
                )
        print(f"  {len(files)} file(s) in {a.data_dir / name} ok")


if __name__ == "__main__":
    main()
