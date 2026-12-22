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
        path = a.data_dir / name / d["file"]
        print(f"{name}: {d['title']}, licence {d['licence']}")
        if not path.exists():
            if a.verify_only:
                raise SystemExit(f"{path} is missing")
            path.parent.mkdir(parents=True, exist_ok=True)
            part = path.with_suffix(".part")
            request = urllib.request.Request(d["url"], headers={"User-Agent": "python-urllib"})
            with urllib.request.urlopen(request, timeout=60) as r, part.open("wb") as f:
                shutil.copyfileobj(r, f, 1 << 20)
            part.replace(path)
        if path.stat().st_size != d["bytes"] or sha256(path) != d["sha256"]:
            raise SystemExit(
                f"{path}: size or SHA-256 differs from the manifest. Delete the file and download it again."
            )
        print(f"  {path} ok")


if __name__ == "__main__":
    main()
