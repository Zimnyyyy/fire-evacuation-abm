"""Builds the static version of the web page in the folder `dist/`.

In this version the model runs in the visitor's browser (Pyodide), so the folder can be published
on any static hosting, e.g. by dragging it onto https://app.netlify.com/drop.

Run in PyCharm: right-click the file -> Run 'build_static'. Run it again after every change of the
model or of the page, then publish the new `dist/` folder.
"""
import json
import shutil
from pathlib import Path

from simulation.webapi import bundle_sources

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"
DIST = ROOT / "dist"
PAGE_FILES = ["index.html", "style.css", "app.js", "worker.js"]


def build():
    DIST.mkdir(exist_ok=True)
    for old in DIST.iterdir():          # start from a clean folder
        if old.is_dir():
            shutil.rmtree(old)
        else:
            old.unlink()
    for name in PAGE_FILES:
        shutil.copyfile(WEB / name, DIST / name)
    shutil.copytree(WEB / "fonts", DIST / "fonts")     # Fira Sans (SIL Open Font License)
    sources = bundle_sources()
    (DIST / "py_bundle.json").write_text(json.dumps(sources), encoding="utf-8")
    files = [f for f in DIST.rglob("*") if f.is_file()]
    total = sum(f.stat().st_size for f in files)
    print(f"Static site written to {DIST} ({len(files)} files, {total / 1024:.0f} KB)")
    print(f"Model files in the bundle: {', '.join(sorted(sources))}")
    print("Publish: drag the 'dist' folder onto https://app.netlify.com/drop")


if __name__ == "__main__":
    build()
