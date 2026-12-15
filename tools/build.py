#!/usr/bin/env python3
"""Build the browser packages from extension/ into dist/:

  dist/firefox/   + dist/yt-downloader-firefox-<ver>.xpi   (Manifest V2, Firefox / LibreWolf / Zen / Waterfox)
  dist/chromium/  + dist/yt-downloader-chromium-<ver>.zip  (Manifest V3, Chrome / Edge / Brave / Opera / Vivaldi)

Usage: python tools/build.py
"""
import json
import os
import shutil
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "extension")
DIST = os.path.join(ROOT, "dist")

ONLY_CHROMIUM = {"manifest.chromium.json", "sw.js"}
ONLY_FIREFOX = {"manifest.json"}


def files():
    for dp, dn, fn in os.walk(SRC):
        dn[:] = [d for d in dn if not d.startswith(".")]
        for f in fn:
            if f.startswith(".") or f.endswith(("~", ".bak")):
                continue
            full = os.path.join(dp, f)
            yield os.path.relpath(full, SRC).replace(os.sep, "/"), full


def build(target):
    out = os.path.join(DIST, target)
    shutil.rmtree(out, ignore_errors=True)
    skip = ONLY_FIREFOX if target == "chromium" else ONLY_CHROMIUM
    for rel, full in files():
        if rel in skip:
            continue
        dest = "manifest.json" if rel == "manifest.chromium.json" else rel
        os.makedirs(os.path.dirname(os.path.join(out, dest)), exist_ok=True)
        shutil.copy2(full, os.path.join(out, dest))
    with open(os.path.join(out, "manifest.json"), encoding="utf-8") as f:
        ver = json.load(f)["version"]
    pkg = os.path.join(DIST, f"yt-downloader-{target}-{ver}." + ("xpi" if target == "firefox" else "zip"))
    with zipfile.ZipFile(pkg, "w", zipfile.ZIP_DEFLATED) as z:
        for dp, _, fn in os.walk(out):
            for f in sorted(fn):
                full = os.path.join(dp, f)
                z.write(full, os.path.relpath(full, out).replace(os.sep, "/"))
    print(pkg)


if __name__ == "__main__":
    os.makedirs(DIST, exist_ok=True)
    for t in ("firefox", "chromium"):
        build(t)
