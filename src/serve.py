#!/usr/bin/env python3
"""Serve the local MotionProof dashboard. Run with python3 src/serve.py."""
import io
import json
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
REPORTS = {
    "baseline_cad": "runs/baseline_motion_report.json",
    "patched_cad": "runs/patched_motion_report.json",
    "specs_manifest": "specs/manifest.json",
}
PUBLIC = set(REPORTS.values()) | {"runs/dashboard_data.json", "ui/index.html",
                                  "ui/app.js", "ui/styles.css"}


def dashboard():
    data = ROOT / "runs/dashboard_data.json"
    if data.is_file():
        return data.read_bytes()
    snapshot = ROOT / "snapshot/dashboard_data.json"
    if snapshot.is_file() and not (ROOT / REPORTS["baseline_cad"]).is_file():
        result = json.loads(snapshot.read_text(encoding="utf-8"))
        result["specs_manifest"] = json.loads((ROOT / REPORTS["specs_manifest"]).read_text(encoding="utf-8"))
        result["external_specs"] = True
        return json.dumps(result).encode()
    result = {"runs": {}}
    for key, filename in REPORTS.items():
        path = ROOT / filename
        result[key] = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    return json.dumps(result).encode()


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def send_head(self):
        path = urlsplit(self.path).path
        if path == "/api/data":
            try:
                content = dashboard()
            except (OSError, ValueError):
                self.send_error(503, "Cannot read the local reports. Try refreshing.")
                return None
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return io.BytesIO(content)

        if path in ("/", "/ui", "/ui/"):
            self.path = "/ui/index.html"
        # Keep credentials, upload caches, and unrelated local files private.
        file = Path(self.translate_path(self.path)).resolve()
        if ROOT in file.parents and file.is_file() and (
            file.relative_to(ROOT).as_posix() in PUBLIC
            or file.parent == ROOT / "assets/views" and file.suffix == ".png"
            or file.parent == ROOT / "assets/demo" and file.suffix in {".mp4", ".jpg"}
            or file.parent == ROOT / "specs" and file.suffix == ".pdf"
        ):
            return super().send_head()
        self.send_error(404)
        return None


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", 8787), Handler) as server:
        print("MotionProof at http://127.0.0.1:8787/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
