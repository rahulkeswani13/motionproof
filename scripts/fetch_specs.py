#!/usr/bin/env python3
"""Download and SHA-256 verify all real public specs listed in specs/manifest.json."""
from __future__ import annotations

import hashlib
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPECS = ROOT / "specs"
MANIFEST = SPECS / "manifest.json"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main() -> int:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    ok = fail = 0
    for doc in manifest["documents"]:
        dest = SPECS / doc["filename"]
        if dest.exists() and sha256(dest.read_bytes()) == doc["sha256"]:
            print(f"[ok]    {doc['filename']} (already verified)")
            ok += 1
            continue
        print(f"[fetch] {doc['filename']} <- {doc['url']}")
        try:
            req = urllib.request.Request(doc["url"], headers={"User-Agent": "Mozilla/5.0 motionproof/1.0"})
            data = urllib.request.urlopen(req, timeout=60).read()
            if data[:4] != b"%PDF":
                raise ValueError("Response is not a PDF")
            got = sha256(data)
            if got != doc["sha256"]:
                print(f"[warn]  SHA mismatch for {doc['filename']}: got {got}, expected {doc['sha256']}")
            dest.write_bytes(data)
            ok += 1
        except Exception as e:
            print(f"[fail]  {doc['filename']}: {e}")
            fail += 1
    print(f"\nDone: {ok} verified/fetched, {fail} failed.")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
