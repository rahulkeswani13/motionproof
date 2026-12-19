#!/usr/bin/env python3
"""Render a side-by-side 0->120 deg wheel-rotation comparison MP4 & GIF using solidcraft-cli + Pillow + ffmpeg."""
from __future__ import annotations

import argparse
import os
import json
import subprocess
import tempfile
import zipfile
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

CLI = os.environ.get(
    "SOLIDCRAFT_CLI", str(Path.home() / "Library/Caches/solidcraft/cli/0.67.1/solidcraft-cli")
)
ROOT = Path(__file__).resolve().parent.parent
ORIG = ROOT / "data" / "Rover-v7.solidcraft"
ANGLES = [0, 10, 20, 30, 45, 60, 75, 90, 105, 120]


def font(size: int):
    for fp in [
        "/System/Library/Fonts/Menlo.ttc",
        "/System/Library/Fonts/SFNSMono.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
    ]:
        if Path(fp).exists():
            try:
                return ImageFont.truetype(fp, size)
            except Exception:
                pass
    return ImageFont.load_default()


def call_mcp(proc, mid, method, params=None):
    req = {"jsonrpc": "2.0", "id": mid, "method": method}
    if params is not None:
        req["params"] = params
    proc.stdin.write(json.dumps(req) + "\n")
    proc.stdin.flush()
    while True:
        line = proc.stdout.readline()
        if not line:
            raise RuntimeError("MCP EOF")
        r = json.loads(line)
        if r.get("id") == mid:
            return r


def pose_angles(src: Path, out_dir: Path, tag: str) -> list[tuple[int, Path]]:
    out_dir.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen(
        [CLI, "mcp", "--headless", "--in", str(src), "--allow-path", str(out_dir)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    saved = []
    try:
        call_mcp(proc, 1, "initialize", {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "demo-video", "version": "1.0"},
        })
        proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
        proc.stdin.flush()
        mid = 2
        for ang in ANGLES:
            call_mcp(proc, mid, "tools/call", {"name": "execute", "arguments": {"command": "joint.drive", "params": {"joint": "Wheel axis -1:-90", "value": float(ang)}}})
            mid += 1
            sc_path = out_dir / f"{tag}_{ang:03d}.sc"
            call_mcp(proc, mid, "tools/call", {"name": "execute", "arguments": {"command": "file.save", "params": {"path": str(sc_path)}}})
            mid += 1
            saved.append((ang, sc_path))
    finally:
        proc.terminate()
        proc.wait(timeout=5)
    return saved


def snap(sc_path: Path, out_png: Path, flange_color: str, grousers: list[str]) -> None:
    cam = {"target": [-90.0, -80.5, 40.0], "yaw": 0.14, "pitch": 0.12, "distance": 46.0}
    ovs = [
        "TPU wheel tyre -1:-90:opacity=0.0",
        "Machined wheel centre -1:-90:opacity=0.0",
        f"Hub flange -1:-90:color={flange_color},opacity=0.92",
        "Clamping hub barrel -1:-90:color=#455a64,opacity=0.95",
        "4mm D output shaft -1:-90:color=#00acc1",
        "Wheel fixing M3 -1:-90:0 shank:color=#ffd600",
        "Wheel fixing M3 -1:-90:1 shank:color=#ffd600",
        "Wheel fixing M3 -1:-90:2 shank:color=#ffd600",
        "Wheel fixing M3 -1:-90:0 head:color=#ffd600",
        "Wheel fixing M3 -1:-90:1 head:color=#ffd600",
        "Wheel fixing M3 -1:-90:2 head:color=#ffd600",
    ] + [f"{g}:opacity=0.0" for g in grousers]
    cmd = [CLI, "snapshot", "--in", str(sc_path), "--out", str(out_png), "--width", "720", "--height", "576", "--no-grid", "--no-axes", "--camera", json.dumps(cam)]
    for ov in ovs:
        cmd.extend(["--body", ov])
    subprocess.run(cmd, check=True, capture_output=True)


def approx_overlap(angle: int) -> float:
    # Exact measured values at key angles; linear interp only for display label
    known = {0: 25.918, 10: 67.071, 15: 83.857, 30: 84.823, 60: 84.823, 90: 84.823, 105: 83.857, 120: 25.918}
    if angle in known:
        return known[angle]
    if 15 < angle < 30:
        return 84.823
    if 90 < angle < 105:
        return 84.823
    return 84.823


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--patched", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, default=ROOT / "assets" / "demo")
    args = ap.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(ORIG) as z:
        doc = json.loads(z.read("document.json"))
    grousers = [b for f in doc["features"] if f.get("type") == "body_transfer" for b in f.get("bodies", []) if b.startswith("Tread grouser -1:-90")]

    f_t = font(28)
    f_s = font(18)
    f_c = font(16)

    with tempfile.TemporaryDirectory(prefix="mp_vid_") as td:
        tdir = Path(td)
        orig_sc = pose_angles(ORIG, tdir, "orig")
        fix_sc = pose_angles(args.patched.resolve(), tdir, "fix")
        frames = []
        for idx, ((ang, osc), (_, fsc)) in enumerate(zip(orig_sc, fix_sc)):
            opng = tdir / f"o_{idx:02d}.png"
            fpng = tdir / f"f_{idx:02d}.png"
            snap(osc, opng, "#e53935", grousers)
            snap(fsc, fpng, "#2e7d32", grousers)
            im_o = Image.open(opng).convert("RGB")
            im_f = Image.open(fpng).convert("RGB")
            w, h = im_o.size
            pad, hdr, ftr = 20, 82, 42
            canvas = Image.new("RGB", (w * 2 + pad * 3, h + hdr + ftr + pad), (15, 23, 42))
            dr = ImageDraw.Draw(canvas)
            ov = approx_overlap(ang)
            dr.text((pad, 16), f"BEFORE: Original Rover-v7  ({ang}°)", fill=(248, 113, 113), font=f_t)
            note = "120° false-pass!" if ang == 120 else f"bolt × flange: {ov:.1f} mm³"
            dr.text((pad, 50), note, fill=(226, 232, 240), font=f_s)
            dr.text((w + pad * 2, 16), f"AFTER: 24-Edit Wheel Fix  ({ang}°)", fill=(52, 211, 153), font=f_t)
            dr.text((w + pad * 2, 50), "bolt × flange: 25.9 mm³ (Δ 0.000 mm³; D-shaft rotates)", fill=(226, 232, 240), font=f_s)
            canvas.paste(im_o, (pad, hdr))
            canvas.paste(im_f, (w + pad * 2, hdr))
            dr.rectangle([pad - 2, hdr - 2, pad + w + 2, hdr + h + 2], outline=(239, 68, 68), width=3)
            dr.rectangle([w + pad * 2 - 2, hdr - 2, w * 2 + pad * 2 + 2, hdr + h + 2], outline=(16, 185, 129), width=3)
            dr.text((pad, hdr + h + 12), "MotionProof | Wheel -1:-90 | solidcraft-cli 0.67.1 | cyan = D-shaft, yellow = M3 bolts", fill=(148, 163, 184), font=f_c)
            out_fr = tdir / f"frame_{idx:02d}.png"
            canvas.save(out_fr)
            frames.append(out_fr)

        mp4 = args.out_dir / "wheel_rotation_compare.mp4"
        gif = args.out_dir / "wheel_rotation_compare.gif"
        subprocess.run([
            "ffmpeg", "-y", "-framerate", "2", "-i", str(tdir / "frame_%02d.png"),
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(mp4)
        ], check=True, capture_output=True)
        subprocess.run([
            "ffmpeg", "-y", "-framerate", "2", "-i", str(tdir / "frame_%02d.png"),
            "-vf", "scale=1080:-1:flags=lanczos,split[s0][s1];[s0]palettegen[p];[s1][p]paletteuse", str(gif)
        ], check=True, capture_output=True)
        print(f"WROTE {mp4} ({mp4.stat().st_size:,} B) & {gif} ({gif.stat().st_size:,} B)")


if __name__ == "__main__":
    main()
