"""Build an installable Home Assistant custom_components zip (no caches)."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / "custom_components" / "colet_milk"
DIST = ROOT / "dist"


def main() -> None:
    manifest = json.loads((PACKAGE / "manifest.json").read_text(encoding="utf-8"))
    version = manifest["version"]
    archive = DIST / f"colet_milk-{version}.zip"
    DIST.mkdir(exist_ok=True)
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(PACKAGE.rglob("*")):
            if not path.is_file():
                continue
            relative = path.relative_to(PACKAGE)
            if "__pycache__" in relative.parts or path.suffix in {".pyc", ".pyo"}:
                continue
            zf.write(path, (Path("custom_components") / "colet_milk" / relative).as_posix())
    print(archive)
    print(f"{len(zipfile.ZipFile(archive).namelist())} files")


if __name__ == "__main__":
    main()
