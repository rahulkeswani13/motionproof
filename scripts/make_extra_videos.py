#!/usr/bin/env python3
"""Render extra 5-second SELENE kinematic-fault videos (MP4 & GIF) with live-measured telemetry.

Generates:
  1. solar_tilt_detach.{mp4,gif}   - Port solar tilt 0 -> 30 deg (actuator eye detaches from clevis)
  2. elbow_clash.{mp4,gif}         - Elbow 0 -> 30 deg (links plunge deeper; gold cylinder detaches)
  3. tool_tilt_clash.{mp4,gif}     - Tool tilt 0 -> 30 deg (wrist hydraulic fork plunges into wrist)
  4. failed_drives_frozen.{mp4,gif}- Turret & Dish az/el commanded 0 -> 30 deg, all return moved=false

Every displayed mm3 value is measured live via solidcraft-cli MCP `inspect.interference`
at the exact posed angle.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from verify_cad import SolidCraftMCP  # noqa: E402

CLI = os.environ.get(
    "SOLIDCRAFT_CLI", str(Path.home() / "Library/Caches/solidcraft/cli/0.67.1/solidcraft-cli")
)
ORIG = ROOT / "data" / "Rover-v7.solidcraft"
SWEEP_ANGLES = [0, 3, 6, 9, 12, 15, 18, 22, 26, 30]


def font(size: int, bold: bool = False):
    candidates = [
        "/System/Library/Fonts/Menlo.ttc",
        "/System/Library/Fonts/SFNSMono.ttf",
        "/System/Library/Fonts/HelveticaNeue.ttc",
        "/System/Library/Fonts/Helvetica.ttc",
    ]
    for fp in candidates:
        if Path(fp).exists():
            try:
                return ImageFont.truetype(fp, size)
            except Exception:
                pass
    return ImageFont.load_default()


def eye_to_cam(eye: list[float], target: list[float]) -> dict[str, Any]:
    """Convert eye/target to SolidCraft view.apply spherical camera (yaw=0 -> +Y, yaw=pi/2 -> +X)."""
    dx = eye[0] - target[0]
    dy = eye[1] - target[1]
    dz = eye[2] - target[2]
    dist = math.sqrt(dx * dx + dy * dy + dz * dz)
    yaw = math.atan2(dx, dy)
    pitch = math.asin(max(-0.999, min(0.999, dz / max(dist, 1e-6))))
    return {"target": target, "yaw": round(yaw, 4), "pitch": round(pitch, 4), "distance": round(dist, 2)}


def snap(sc_path: Path, out_png: Path, cam: dict[str, Any], overrides: list[str], w: int = 860, h: int = 640) -> None:
    if "eye" in cam:
        cam = eye_to_cam(cam["eye"], cam["target"])
    cmd = [
        CLI, "snapshot",
        "--in", str(sc_path),
        "--out", str(out_png),
        "--width", str(w),
        "--height", str(h),
        "--no-grid", "--no-axes",
        "--camera", json.dumps(cam),
    ]
    for ov in overrides:
        cmd.extend(["--body", ov])
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"snapshot failed ({res.returncode}): {res.stderr[:500]}")


def pair_vol(mcp: SolidCraftMCP, a: str, b: str) -> float:
    r = mcp.exec("inspect.interference", {"bodies": [a], "against": [b], "budget_s": 10.0})
    for x in r.get("interferences", []):
        return round(float(x["volume_mm3"]), 3)
    return 0.0


SCENES: dict[str, dict[str, Any]] = {
    "solar": {
        "slug": "solar_tilt_detach",
        "title": "Port Solar Tilt: Actuator Detaches from Wing",
        "subtitle": "Red rod & eye pull completely off the yellow wing clevis and out of the cyan underside rib",
        "joint": "Port solar tilt articulation",
        "footer": "MotionProof | Rover-v7.solidcraft (untouched) | solidcraft-cli 0.67.1 | geometric interpenetration",
        "camera": {"target": [-58.0, -168.0, 178.0], "yaw": -2.485, "pitch": 0.349, "distance": 99.4},
        "overrides": [
            "Solar actuator rod (-1, -62):color=#e53935",
            "Solar actuator eye (-1, -62, 'wing'):color=#e53935",
            "Solar actuator wing clevis (-1, -62):color=#ffd600",
            "Solar underside rib (-1, -62):color=#00acc1,opacity=0.82",
        ],
        "series": [
            {
                "label": "Eye × wing clevis",
                "a": "Solar actuator eye (-1, -62, 'wing')",
                "b": "Solar actuator wing clevis (-1, -62)",
                "color": (248, 113, 113),
                "note_end": "DETACHED",
            },
            {
                "label": "Rod × underside rib",
                "a": "Solar actuator rod (-1, -62)",
                "b": "Solar underside rib (-1, -62)",
                "color": (34, 211, 238),
                "note_end": "-97% overlap",
            },
        ],
        "legend": [
            ((229, 57, 53), "Actuator rod + eye"),
            ((255, 214, 0), "Wing clevis"),
            ((0, 172, 193), "Underside rib"),
        ],
    },
    "elbow": {
        "slug": "elbow_clash",
        "title": "Robotic Arm Elbow: Links Clash & Cylinder Detaches",
        "subtitle": "Elbow link plunges deeper into shoulder link while hydraulic gold cylinder separates from ear 10",
        "joint": "Elbow articulation",
        "footer": "MotionProof | Rover-v7.solidcraft (untouched) | solidcraft-cli 0.67.1 | geometric interpenetration",
        "camera": {"target": [254.0, -15.0, 272.0], "yaw": 0.44, "pitch": 0.34, "distance": 124.0},
        "overrides": [
            "Elbow actuator case:opacity=0.14",
            "Shoulder link -9:color=#fb8c00,opacity=0.82",
            "Elbow link -9:color=#e53935,opacity=0.62",
            "Elbow hydraulic gold cylinder:color=#00acc1",
            "Elbow actuator ear 10:color=#ffd600",
            "Elbow actuator ear -14:color=#ec4899",
            "Elbow hydraulic barrel eye fork:color=#38bdf8",
        ],
        "series": [
            {
                "label": "Elbow × shoulder link (-9)",
                "a": "Elbow link -9",
                "b": "Shoulder link -9",
                "color": (248, 113, 113),
                "note_end": "WORSE CLASH",
            },
            {
                "label": "Fork × actuator ear (-14)",
                "a": "Elbow hydraulic barrel eye fork",
                "b": "Elbow actuator ear -14",
                "color": (244, 114, 182),
                "note_end": "SEPARATING",
            },
            {
                "label": "Gold cyl × ear (10)",
                "a": "Elbow hydraulic gold cylinder",
                "b": "Elbow actuator ear 10",
                "color": (250, 204, 21),
                "note_end": "DETACHED",
            },
        ],
        "legend": [
            ((229, 57, 53), "Elbow link -9"),
            ((251, 140, 0), "Shoulder link -9"),
            ((0, 172, 193), "Gold cylinder"),
            ((255, 214, 0), "Ear 10"),
        ],
    },
    "tool": {
        "slug": "tool_tilt_clash",
        "title": "Wrist Tool Tilt: Hydraulic Fork Plunges into Wrist",
        "subtitle": "As tool tilt sweeps 0° → 30°, the red rod eye fork drives nearly 3× deeper into the cyan wrist",
        "joint": "Tool tilt articulation",
        "footer": "MotionProof | Rover-v7.solidcraft (untouched) | solidcraft-cli 0.67.1 | geometric interpenetration",
        "camera": {"target": [408.0, 6.0, 258.0], "yaw": 2.75, "pitch": 0.38, "distance": 112.0},
        "overrides": [
            "Tool tilt actuator case:opacity=0.14",
            "Wrist hydraulic rod eye fork:color=#e53935",
            "Tool wrist:color=#00acc1,opacity=0.78",
            "Wrist hydraulic gold cylinder:color=#ffd600",
            "Distal wrist link 5:opacity=0.16",
        ],
        "series": [
            {
                "label": "Rod eye fork × tool wrist",
                "a": "Wrist hydraulic rod eye fork",
                "b": "Tool wrist",
                "color": (248, 113, 113),
                "note_end": "2.7× DEEPER",
            },
            {
                "label": "Distal link (-9) × wrist",
                "a": "Distal wrist link -9",
                "b": "Tool wrist",
                "color": (56, 189, 248),
                "note_end": "CLASH",
            },
        ],
        "legend": [
            ((229, 57, 53), "Rod eye fork"),
            ((0, 172, 193), "Tool wrist"),
            ((255, 214, 0), "Gold cylinder"),
        ],
    },
}

FAILED_SCENE = {
    "slug": "failed_drives_frozen",
    "camera": {"eye": [-195.0, -305.0, 315.0], "target": [-108.0, 0.0, 195.0], "fov_deg": 37.0},
    "overrides": [
        "Turret gimbal crosshead:color=#f59e0b",
        "Turret elevation fork -52:color=#f59e0b",
        "Turret elevation fork 48:color=#f59e0b",
        "Turret rotating collar:color=#ef4444",
        "Turret tilt actuator case:color=#ef4444",
        "Dish yaw rotating ring:color=#ef4444",
        "Dish mast:color=#f59e0b",
        "Dish pivot fork -12:color=#f59e0b",
        "Dish pivot fork 9:color=#f59e0b",
        "Dish rear pivot hub:color=#ef4444",
        "Dish rear backing plate:color=#ef4444",
        "Dish RF feed:color=#ef4444",
    ],
    "drives": [
        {"name": "Turret azimuth", "orig": 0.0, "color": (245, 158, 11)},
        {"name": "Turret elevation", "orig": -12.0, "color": (239, 68, 68)},
        {"name": "Dish azimuth", "orig": 0.0, "color": (245, 158, 11)},
        {"name": "Dish elevation", "orig": 0.0, "color": (239, 68, 68)},
    ],
}


def draw_spark_chart(
    dr: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    values: list[float],
    idx: int,
    max_val: float,
    color: tuple[int, int, int],
    label: str,
    note_end: str,
    f_lbl,
    f_val,
    f_sm,
) -> None:
    x0, y0, x1, y1 = box
    dr.rounded_rectangle([x0, y0, x1, y1], radius=10, fill=(30, 41, 59), outline=(51, 65, 85), width=2)
    cur = values[idx]
    v0 = values[0]
    delta = cur - v0
    dr.text((x0 + 16, y0 + 12), label, fill=(226, 232, 240), font=f_lbl)
    val_txt = f"{cur:.1f} mm³"
    dr.text((x0 + 16, y0 + 36), val_txt, fill=color, font=f_val)
    badge = f"Δ {delta:+.1f} mm³"
    if idx == len(values) - 1 and note_end:
        badge = f"{delta:+.1f} mm³ · {note_end}"
    dr.text((x0 + 16, y0 + 66), badge, fill=(148, 163, 184), font=f_sm)

    # Chart plot area
    px0, py0, px1, py1 = x0 + 16, y0 + 96, x1 - 16, y1 - 24
    dr.line([(px0, py1), (px1, py1)], fill=(71, 85, 105), width=2)
    dr.line([(px0, py0), (px0, py1)], fill=(71, 85, 105), width=1)
    top = max(max_val * 1.12, 1.0)
    n = len(values)
    # Dashed ghost line of full curve
    pts_all = [
        (px0 + (px1 - px0) * (i / max(n - 1, 1)), py1 - (py1 - py0) * (v / top))
        for i, v in enumerate(values)
    ]
    for i in range(n - 1):
        dr.line([pts_all[i], pts_all[i + 1]], fill=(71, 85, 105), width=2)
    # Active curve up to idx
    if idx > 0:
        dr.line(pts_all[: idx + 1], fill=color, width=4)
    cx, cy = pts_all[idx]
    dr.ellipse([cx - 6, cy - 6, cx + 6, cy + 6], fill=color, outline=(255, 255, 255), width=2)
    dr.text((px0, py1 + 4), "0°", fill=(100, 116, 139), font=f_sm)
    dr.text((px1 - 24, py1 + 4), "30°", fill=(100, 116, 139), font=f_sm)


def compose_sweep_frame(
    scene: dict[str, Any],
    cad_png: Path,
    angle: int,
    idx: int,
    series_vals: list[list[float]],
    out_png: Path,
) -> None:
    im = Image.open(cad_png).convert("RGB")
    cw, ch = im.size  # 860 x 640
    pad = 22
    hdr = 86
    ftr = 42
    panel_w = 408
    W = pad + cw + pad + panel_w + pad
    H = hdr + ch + ftr + 14

    canvas = Image.new("RGB", (W, H), (15, 23, 42))
    dr = ImageDraw.Draw(canvas)

    f_t = font(28)
    f_s = font(16)
    f_ang = font(42)
    f_lbl = font(17)
    f_val = font(24)
    f_sm = font(14)

    dr.text((pad, 15), scene["title"], fill=(248, 250, 252), font=f_t)
    dr.text((pad, 52), scene["subtitle"], fill=(148, 163, 184), font=f_s)

    # Paste CAD frame
    canvas.paste(im, (pad, hdr))
    dr.rectangle([pad - 2, hdr - 2, pad + cw + 2, hdr + ch + 2], outline=(239, 68, 68), width=3)

    # Angle pill on CAD top-left
    dr.rounded_rectangle([pad + 14, hdr + 14, pad + 162, hdr + 66], radius=10, fill=(15, 23, 42), outline=(239, 68, 68), width=2)
    dr.text((pad + 28, hdr + 18), f"{angle:2d}°", fill=(248, 113, 113), font=f_ang)
    dr.text((pad + 106, hdr + 30), "/ 30°", fill=(148, 163, 184), font=f_s)

    # Color legend pill at bottom-left of CAD
    lx = pad + 14
    ly = hdr + ch - 36
    leg_w = sum(30 + len(txt) * 8 + 14 for _, txt in scene["legend"]) + 10
    dr.rounded_rectangle([lx, ly, min(lx + leg_w, pad + cw - 14), ly + 26], radius=6, fill=(15, 23, 42))
    cx = lx + 10
    for col, txt in scene["legend"]:
        dr.rectangle([cx, ly + 7, cx + 12, ly + 19], fill=col)
        dr.text((cx + 18, ly + 5), txt, fill=(226, 232, 240), font=f_sm)
        cx += 18 + len(txt) * 8 + 18

    # Right-hand telemetry panel
    rx0 = pad + cw + pad
    rx1 = rx0 + panel_w
    dr.text((rx0, hdr + 2), f"LIVE MEASUREMENTS · {scene['joint']}", fill=(148, 163, 184), font=f_sm)
    # Progress bar
    bar_y = hdr + 24
    dr.rounded_rectangle([rx0, bar_y, rx1, bar_y + 10], radius=5, fill=(30, 41, 59))
    fill_w = max(8, int((rx1 - rx0) * (angle / 30.0)))
    dr.rounded_rectangle([rx0, bar_y, rx0 + fill_w, bar_y + 10], radius=5, fill=(239, 68, 68))

    n_ser = len(scene["series"])
    avail_h = ch - 48
    gap = 14
    card_h = (avail_h - gap * (n_ser - 1)) // n_ser
    y_cur = hdr + 48
    for s_info, vals in zip(scene["series"], series_vals):
        draw_spark_chart(
            dr, (rx0, y_cur, rx1, y_cur + card_h),
            vals, idx, max(vals), s_info["color"], s_info["label"], s_info["note_end"],
            f_lbl, f_val, f_sm,
        )
        y_cur += card_h + gap

    dr.text((pad, hdr + ch + 14), scene["footer"], fill=(148, 163, 184), font=f_sm)
    canvas.save(out_png)


def render_failed_drives(out_dir: Path, tdir: Path, preview_only: bool) -> None:
    cad_png = tdir / "failed_base.png"
    snap(ORIG, cad_png, FAILED_SCENE["camera"], FAILED_SCENE["overrides"], w=860, h=640)
    if preview_only:
        preview_out = out_dir / "preview_failed.png"
        compose_failed_frame(cad_png, 30, preview_out)
        print(f"PREVIEW {preview_out}")
        return

    frames_dir = tdir / "failed_frames"
    frames_dir.mkdir(exist_ok=True)
    # Smooth 5-second animation at 10 fps = 50 frames (0 -> 30 -> 30 hold -> 0)
    seq = [round(30 * (i / 24)) for i in range(25)] + [30] * 15 + [round(30 * (1 - i / 9)) for i in range(10)]
    for i, cmd_deg in enumerate(seq):
        compose_failed_frame(cad_png, cmd_deg, frames_dir / f"frame_{i:02d}.png")

    mp4 = out_dir / f"{FAILED_SCENE['slug']}.mp4"
    gif = out_dir / f"{FAILED_SCENE['slug']}.gif"
    encode_video(frames_dir, 10, mp4, gif)


def compose_failed_frame(cad_png: Path, cmd_deg: int, out_png: Path) -> None:
    im = Image.open(cad_png).convert("RGB")
    cw, ch = im.size
    pad, hdr, ftr, panel_w = 22, 86, 42, 408
    W = pad + cw + pad + panel_w + pad
    H = hdr + ch + ftr + 14
    canvas = Image.new("RGB", (W, H), (15, 23, 42))
    dr = ImageDraw.Draw(canvas)

    f_t = font(28)
    f_s = font(16)
    f_lbl = font(18)
    f_big = font(19)
    f_sm = font(14)

    dr.text((pad, 15), "Silent Failed Drives: 4 of 4 Joints Stay Frozen", fill=(248, 250, 252), font=f_t)
    dr.text((pad, 52), "Commanding 0° → 30° returns moved=false (unconnected) with zero motion on turret & dish", fill=(148, 163, 184), font=f_s)

    canvas.paste(im, (pad, hdr))
    dr.rectangle([pad - 2, hdr - 2, pad + cw + 2, hdr + ch + 2], outline=(245, 158, 11), width=3)

    # Floating badge on CAD frame
    dr.rounded_rectangle([pad + 14, hdr + 14, pad + 422, hdr + 66], radius=10, fill=(15, 23, 42), outline=(245, 158, 11), width=2)
    dr.text((pad + 28, hdr + 29), f"COMMANDED: {cmd_deg:2d}°   ACTUAL: FROZEN", fill=(251, 191, 36), font=f_lbl)

    # Legend
    dr.rounded_rectangle([pad + 14, hdr + ch - 36, pad + 432, hdr + ch - 10], radius=6, fill=(15, 23, 42))
    dr.rectangle([pad + 24, hdr + ch - 29, pad + 36, hdr + ch - 17], fill=(245, 158, 11))
    dr.text((pad + 42, hdr + ch - 31), "Unconnected forks / mast", fill=(226, 232, 240), font=f_sm)
    dr.rectangle([pad + 276, hdr + ch - 29, pad + 288, hdr + ch - 17], fill=(239, 68, 68))
    dr.text((pad + 294, hdr + ch - 31), "Frozen payload", fill=(226, 232, 240), font=f_sm)

    # Right panel: 4 live dial gauges
    rx0 = pad + cw + pad
    rx1 = rx0 + panel_w
    dr.text((rx0, hdr + 2), "SOLIDCRAFT-CLI JOINT.DRIVE STATUS", fill=(148, 163, 184), font=f_sm)
    gap = 12
    card_h = (ch - 26 - gap * 3) // 4
    y = hdr + 26
    for d in FAILED_SCENE["drives"]:
        dr.rounded_rectangle([rx0, y, rx1, y + card_h], radius=10, fill=(30, 41, 59), outline=(51, 65, 85), width=2)
        dr.text((rx0 + 16, y + 14), d["name"], fill=(248, 250, 252), font=f_lbl)
        dr.text((rx0 + 16, y + 44), f"cmd {cmd_deg:2d}° → actual {d['orig']:.0f}°", fill=(251, 191, 36), font=f_big)
        dr.text((rx0 + 16, y + 76), "moved=false · unconnected", fill=(248, 113, 113), font=f_sm)
        dr.text((rx0 + 16, y + 98), "conflicts=[] · errors=[]", fill=(148, 163, 184), font=f_sm)

        # Mini dial on right side of card
        cx, cy, r = rx1 - 56, y + card_h // 2 + 2, 38
        dr.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(71, 85, 105), width=2)
        # Commanded swept wedge/needle (amber)
        ang_cmd = math.radians(-90 + cmd_deg * 2.5)
        tx = cx + math.cos(ang_cmd) * (r - 6)
        ty = cy + math.sin(ang_cmd) * (r - 6)
        dr.line([(cx, cy), (tx, ty)], fill=(251, 191, 36), width=3)
        dr.ellipse([tx - 4, ty - 4, tx + 4, ty + 4], fill=(251, 191, 36))
        # Frozen actual needle (red)
        ang_act = math.radians(-90 + d["orig"] * 2.5)
        ax = cx + math.cos(ang_act) * (r - 8)
        ay = cy + math.sin(ang_act) * (r - 8)
        dr.line([(cx, cy), (ax, ay)], fill=(239, 68, 68), width=4)
        dr.ellipse([cx - 5, cy - 5, cx + 5, cy + 5], fill=(248, 250, 252))
        dr.text((cx - 25, cy + 14), "FROZEN", fill=(248, 113, 113), font=f_sm)
        y += card_h + gap

    dr.text((pad, hdr + ch + 14), "MotionProof | Rover-v7.solidcraft (untouched) | solidcraft-cli 0.67.1 | baseline_motion_report.json", fill=(148, 163, 184), font=f_sm)
    canvas.save(out_png)


def encode_video(frames_dir: Path, fps: int, mp4: Path, gif: Path) -> None:
    subprocess.run([
        "ffmpeg", "-y", "-framerate", str(fps), "-i", str(frames_dir / "frame_%02d.png"),
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", "-movflags", "+faststart", str(mp4),
    ], check=True, capture_output=True)
    subprocess.run([
        "ffmpeg", "-y", "-framerate", str(fps), "-i", str(frames_dir / "frame_%02d.png"),
        "-vf", "scale=1080:-1:flags=lanczos,split[s0][s1];[s0]palettegen=max_colors=128[p];[s1][p]paletteuse=dither=bayer",
        str(gif),
    ], check=True, capture_output=True)
    print(f"WROTE {mp4} ({mp4.stat().st_size:,} B) & {gif} ({gif.stat().st_size:,} B)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", type=Path, default=ROOT / "assets" / "demo")
    ap.add_argument("--scenes", nargs="+", default=["solar", "elbow", "tool", "failed"])
    ap.add_argument("--preview-only", action="store_true")
    args = ap.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    sweep_keys = [k for k in args.scenes if k in SCENES]

    with tempfile.TemporaryDirectory(prefix="mp_extra_") as td:
        tdir = Path(td)
        posed: dict[str, list[tuple[int, Path]]] = {}
        telemetry: dict[str, list[list[float]]] = {}

        if sweep_keys:
            print("Opening single warm MCP session to pose & measure...")
            mcp = SolidCraftMCP(CLI, ORIG, tdir)
            try:
                for key in sweep_keys:
                    sc = SCENES[key]
                    angles = [0, 30] if args.preview_only else SWEEP_ANGLES
                    posed[key] = []
                    ser_vals = [[] for _ in sc["series"]]
                    for ang in angles:
                        r = mcp.exec("joint.drive", {"joint": sc["joint"], "value": float(ang)})
                        if r.get("moved") is False and ang != 0:
                            print(f"WARNING: {sc['joint']} moved=false at {ang}")
                        for si, s_info in enumerate(sc["series"]):
                            v = pair_vol(mcp, s_info["a"], s_info["b"])
                            ser_vals[si].append(v)
                        sc_path = tdir / f"{key}_{ang:02d}.sc"
                        mcp.exec("file.save", {"path": str(sc_path)})
                        posed[key].append((ang, sc_path))
                    # Restore joint before next scene
                    mcp.exec("joint.drive", {"joint": sc["joint"], "value": 0.0})
                    telemetry[key] = ser_vals
                    print(f"Measured {key}:", {sc["series"][i]["label"]: ser_vals[i] for i in range(len(ser_vals))})
            finally:
                mcp.close()

        for key in sweep_keys:
            sc = SCENES[key]
            vals = telemetry[key]
            if args.preview_only:
                ang, sc_path = posed[key][-1]
                cad_png = tdir / f"prev_{key}.png"
                snap(sc_path, cad_png, sc["camera"], sc["overrides"])
                out_png = args.out_dir / f"preview_{key}.png"
                compose_sweep_frame(sc, cad_png, ang, len(vals[0]) - 1, vals, out_png)
                print(f"PREVIEW {out_png}")
            else:
                frames_dir = tdir / f"{key}_frames"
                frames_dir.mkdir(exist_ok=True)
                for idx, (ang, sc_path) in enumerate(posed[key]):
                    cad_png = tdir / f"{key}_cad_{idx:02d}.png"
                    snap(sc_path, cad_png, sc["camera"], sc["overrides"])
                    compose_sweep_frame(sc, cad_png, ang, idx, vals, frames_dir / f"frame_{idx:02d}.png")
                    print(f"  {key} frame {idx+1}/{len(posed[key])} ({ang}°)")
                mp4 = args.out_dir / f"{sc['slug']}.mp4"
                gif = args.out_dir / f"{sc['slug']}.gif"
                encode_video(frames_dir, 2, mp4, gif)
                # Persist exact telemetry JSON next to repo runs/ (gitignored) or stdout
                t_out = args.out_dir / f"{sc['slug']}_telemetry.json"
                t_out.write_text(json.dumps({
                    "joint": sc["joint"],
                    "angles_deg": [a for a, _ in posed[key]],
                    "series": [
                        {"label": s["label"], "a": s["a"], "b": s["b"], "values_mm3": vals[i]}
                        for i, s in enumerate(sc["series"])
                    ],
                }, indent=2), encoding="utf-8")

        if "failed" in args.scenes:
            render_failed_drives(args.out_dir, tdir, args.preview_only)


if __name__ == "__main__":
    main()
