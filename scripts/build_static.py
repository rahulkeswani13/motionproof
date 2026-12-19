#!/usr/bin/env python3
"""Build the Vercel site from the reviewed snapshot, without private local run files."""
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"


def main():
    data = json.loads((ROOT / "snapshot/dashboard_data.json").read_text(encoding="utf-8"))
    data["specs_manifest"] = json.loads((ROOT / "specs/manifest.json").read_text(encoding="utf-8"))
    data["external_specs"] = True
    # The hosted results need the repair counts, but not workstation paths or API IDs.
    for key in ("baseline_cad", "patched_cad"):
        if data.get(key):
            data[key].pop("cli", None)
    for run in data["runs"].values():
        run.pop("response_id", None)
        if run.get("round2_repair"):
            run["round2_repair"].pop("response_id", None)

    if DIST.exists():
        shutil.rmtree(DIST)
    for name in ("ui/index.html", "ui/app.js", "ui/styles.css", "specs/manifest.json"):
        (DIST / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, DIST / name)
    shutil.copyfile(DIST / "ui/index.html", DIST / "index.html")

    views = DIST / "assets/views"
    views.mkdir(parents=True)
    for name in ("flange30_before", "flange30_after", "solar30_before", "hero_iso",
                 "side", "suspension_closeup", "top", "rear"):
        filename = name + ".png"
        shutil.copyfile(ROOT / "assets/views" / filename, views / filename)
    demo = DIST / "assets/demo"
    demo.mkdir()
    for movie in (ROOT / "assets/demo").glob("*.mp4"):
        for asset in (movie, movie.with_suffix(".jpg")):
            shutil.copyfile(asset, demo / asset.name)
    (DIST / "runs").mkdir()
    (DIST / "runs/dashboard_data.json").write_text(json.dumps(data), encoding="utf-8")
    print(f"Built static dashboard at {DIST}")


if __name__ == "__main__":
    main()
