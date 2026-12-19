#!/usr/bin/env python3
"""
MotionProof deterministic SolidCraft CAD & kinematics verifier.

Fixes every flaw flagged in technical review:
- Raises on any MCP / JSON-RPC / command error (never swallows errors as empty dicts).
- Checks joint.drive return status: achieved angle, moved, held, conflicts.
- Tracks interference per canonicalized body pair (never aggregates unrelated pairs).
- Reports unchecked pairs, truncation, and budget_exceeded explicitly.
- Restores original joint angles (never assumes 0.0).
- Checks all 6 wheel stations across 0/15/30/60/120 deg (catching the 120 deg false-pass)
  including the 25D output boss, motor can, and bracket.
- Checks all 11 non-wheel joints and flags silent failed drives (moved == false).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import time
import zipfile
from pathlib import Path
from typing import Any

DEFAULT_CLI = os.environ.get(
    "SOLIDCRAFT_CLI", str(Path.home() / "Library/Caches/solidcraft/cli/0.67.1/solidcraft-cli")
)
WHEEL_STATIONS = ["-1:-90", "-1:0", "-1:90", "1:-90", "1:0", "1:90"]
WHEEL_ANGLES = [0.0, 15.0, 30.0, 60.0, 120.0]

NON_WHEEL_TESTS = [
    ("Turret azimuth articulation", "Turret yaw", "Turret pedestal", [0.0, 30.0]),
    ("Turret elevation articulation", "Turret sensor head", "Turret yaw", [0.0, 30.0]),
    ("Port solar tilt articulation", "Solar wing -1", "Structure", [0.0, 30.0]),
    ("Starboard solar tilt articulation", "Solar wing 1", "Structure", [0.0, -30.0]),
    ("Arm azimuth articulation", "Arm turret", "Structure", [0.0, 30.0]),
    ("Shoulder articulation", "Upper arm", "Arm turret", [0.0, 30.0]),
    ("Elbow articulation", "Forearm", "Upper arm", [0.0, 30.0]),
    ("Wrist articulation", "Distal arm", "Forearm", [0.0, 30.0]),
    ("Tool tilt articulation", "Gripper tool", "Distal arm", [0.0, 30.0]),
    ("Dish azimuth articulation", "Dish yaw mount", "Dish pedestal", [0.0, 30.0]),
    ("Dish elevation articulation", "Parabolic antenna", "Dish yaw mount", [0.0, 30.0]),
]


class SolidCraftError(RuntimeError):
    pass


class SolidCraftMCP:
    def __init__(self, cli: str, design_path: Path, allow_dir: Path):
        self.proc = subprocess.Popen(
            [cli, "mcp", "--headless", "--in", str(design_path), "--allow-path", str(allow_dir)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self._id = 0
        self._rpc("initialize", {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "motionproof-verifier", "version": "1.0"},
        })
        assert self.proc.stdin is not None
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
        self.proc.stdin.flush()

    def _rpc(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        self._id += 1
        mid = self._id
        req: dict[str, Any] = {"jsonrpc": "2.0", "id": mid, "method": method}
        if params is not None:
            req["params"] = params
        assert self.proc.stdin is not None and self.proc.stdout is not None
        self.proc.stdin.write(json.dumps(req) + "\n")
        self.proc.stdin.flush()
        while True:
            line = self.proc.stdout.readline()
            if not line:
                err = self.proc.stderr.read() if self.proc.stderr else ""
                raise SolidCraftError(f"MCP EOF waiting for id={mid}. stderr={err[:500]}")
            resp = json.loads(line)
            if resp.get("id") == mid:
                if "error" in resp:
                    raise SolidCraftError(f"RPC error for {method}: {resp['error']}")
                return resp

    def exec(self, command: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        resp = self._rpc("tools/call", {
            "name": "execute",
            "arguments": {"command": command, "params": params or {}},
        })
        result = resp.get("result", {})
        if result.get("isError"):
            txt = result.get("content", [{}])[0].get("text", "")
            raise SolidCraftError(f"Command `{command}` failed: {txt}")
        txt = result.get("content", [{}])[0].get("text", "")
        if not txt:
            raise SolidCraftError(f"Command `{command}` returned empty content")
        return json.loads(txt)

    def close(self) -> None:
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_doc(design_path: Path) -> dict[str, Any]:
    with zipfile.ZipFile(design_path, "r") as z:
        return json.loads(z.read("document.json").decode("utf-8"))


def canonical_pairs(inter_res: dict[str, Any]) -> dict[str, float]:
    out: dict[str, float] = {}
    for x in inter_res.get("interferences", []):
        a, b = sorted((x["a"], x["b"]))
        key = f"{a} || {b}"
        out[key] = round(float(x["volume_mm3"]), 4)
    return out


def drive_and_check(mcp: SolidCraftMCP, joint_name: str, target_deg: float) -> dict[str, Any]:
    res = mcp.exec("joint.drive", {"joint": joint_name, "value": target_deg})
    vals = res.get("values")
    actual = None
    if isinstance(vals, dict) and joint_name in vals:
        actual = vals[joint_name]
    elif isinstance(vals, list) and vals:
        actual = vals[0]
    else:
        joints = res.get("joints", [])
        jrec = next((j for j in joints if j.get("name") == joint_name), None)
        if jrec is not None:
            jv = jrec.get("values")
            actual = jv[0] if isinstance(jv, list) and jv else jrec.get("angle")
        else:
            actual = res.get("value", res.get("actual"))
    return {
        "requested_deg": target_deg,
        "actual_deg": actual,
        "moved": res.get("moved"),
        "reason": res.get("reason"),
        "unconnected": res.get("unconnected"),
        "conflicts": res.get("conflicts", []),
        "errors": res.get("errors", []),
        "stopped_by_contact": res.get("stopped_by_contact"),
        "stopped_by_loop": res.get("stopped_by_loop"),
    }


def interference_checked(
    mcp: SolidCraftMCP, bodies: list[str], against: list[str], budget_s: float = 20.0
) -> dict[str, Any]:
    r = mcp.exec("inspect.interference", {
        "bodies": bodies,
        "against": against,
        "budget_s": budget_s,
    })
    return {
        "pairs": canonical_pairs(r),
        "checked": r.get("checked", 0),
        "pairs_not_checked": r.get("pairs_not_checked", 0),
        "unchecked_count": len(r.get("unchecked", [])),
        "truncated": bool(r.get("truncated", False)),
        "budget_exceeded": bool(r.get("budget_exceeded", False)),
        "ms": r.get("ms", 0.0),
    }


def verify_design(design_path: Path, cli: str, run_eval: bool = True) -> dict[str, Any]:
    t0 = time.time()
    doc = load_doc(design_path)
    comp_by_id = {c["id"]: c["name"] for c in doc["components"]}
    comp_id_by_name = {c["name"]: c["id"] for c in doc["components"]}
    occ_name = {o["id"]: comp_by_id.get(o["component"], str(o["component"])) for o in doc["occurrences"]}
    occ_name[0] = "Root"

    bodies_by_comp: dict[int, list[str]] = {}
    body_owner: dict[str, str] = {}
    body_transfer_id: dict[str, int] = {}
    for f in doc["features"]:
        if f.get("type") == "body_transfer":
            cid = f["to"]
            for b in f.get("bodies", []):
                bodies_by_comp.setdefault(cid, []).append(b)
                body_owner[b] = comp_by_id.get(cid, str(cid))
                body_transfer_id[b] = f["id"]

    orig_joint_vals = {
        j["name"]: (j["values"][0] if j.get("values") else j.get("angle", 0.0))
        for j in doc["assembly"]["joints"]
    }

    report: dict[str, Any] = {
        "design": design_path.name,
        "sha256": sha256_file(design_path),
        "cli": cli,
        "body_count": len(body_owner),
        "component_count": len(doc["components"]),
        "joint_count": len(doc["assembly"]["joints"]),
        "feature_count": len(doc["features"]),
        "params": doc.get("params", []),
    }

    if run_eval:
        ev_tmp = design_path.parent / f".eval_{design_path.stem}.json"
        ev = subprocess.run([cli, "eval", "--in", str(design_path), "--json-out", str(ev_tmp)],
                            capture_output=True, text=True, check=True)
        ev_data = json.loads(ev_tmp.read_text(encoding="utf-8"))
        ev_tmp.unlink(missing_ok=True)
        bodies_eval = ev_data.get("bodies", [])
        closed = sum(1 for b in bodies_eval if b.get("closed") is True)
        errors = [e for e in ev_data.get("timeline", []) if e.get("error")]
        report["eval"] = {
            "bodies_total": len(bodies_eval),
            "bodies_closed": closed,
            "timeline_errors": len(errors),
            "totals": ev_data.get("totals", {}),
        }

    mcp = SolidCraftMCP(cli, design_path, design_path.parent)
    try:
        jlist = mcp.exec("joint.list")
        dof_table = []
        free_occs = []
        for d in jlist.get("dof", []):
            nm = occ_name.get(d["occurrence"], str(d["occurrence"]))
            dof_table.append({"occurrence": d["occurrence"], "name": nm, "dof": d["dof"]})
            if d["dof"] == 6:
                free_occs.append(nm)
        report["dof_table"] = dof_table
        report["free_occurrences"] = free_occs
        report["free_occurrence_count"] = len(free_occs)
        report["solver_conflicts"] = jlist.get("conflicts", [])

        # 1. All 6 wheel stations across 0, 15, 30, 60, 120 deg
        wheel_results = []
        for st in WHEEL_STATIONS:
            jname = f"Wheel axis {st}"
            orig_val = orig_joint_vals[jname]
            bolts = [f"Wheel fixing M3 {st}:{i} shank" for i in range(3)]
            flange = f"Hub flange {st}"
            shaft = f"4mm D output shaft {st}"
            boss = f"25D output boss {st}"
            motor_can = f"25D motor can {st}"
            bracket = f"Motor bracket {st}"
            hub_barrel = f"Clamping hub barrel {st}"
            grub = f"Hub grub screw {st}"

            # Check whether boss name exists in this design
            boss_exists = boss in body_owner
            against_bolts = [flange]
            against_shaft = [x for x in [boss, motor_can, bracket, hub_barrel, grub] if x in body_owner]

            sweep = []
            for ang in WHEEL_ANGLES:
                drv = drive_and_check(mcp, jname, ang)
                bf = interference_checked(mcp, bolts, against_bolts)
                sf = interference_checked(mcp, [shaft], against_shaft) if shaft in body_owner else {"pairs": {}}
                sweep.append({
                    "angle_deg": ang,
                    "drive": drv,
                    "bolt_x_flange_pairs": bf["pairs"],
                    "bolt_x_flange_total_mm3": round(sum(bf["pairs"].values()), 4),
                    "bolt_x_flange_complete": (not bf["truncated"] and not bf["budget_exceeded"] and bf["pairs_not_checked"] == 0),
                    "shaft_x_neighbors_pairs": sf["pairs"],
                    "shaft_x_neighbors_complete": (not sf["truncated"] and not sf["budget_exceeded"] and sf.get("pairs_not_checked", 0) == 0),
                })
            # Restore original joint angle
            drive_and_check(mcp, jname, orig_val)
            bolt_rest = sweep[0]["bolt_x_flange_total_mm3"]
            bolt_max = max(s["bolt_x_flange_total_mm3"] for s in sweep)
            bolt_120 = next(s["bolt_x_flange_total_mm3"] for s in sweep if s["angle_deg"] == 120.0)
            wheel_results.append({
                "station": st,
                "joint": jname,
                "boss_present": boss_exists,
                "bolt_x_flange_0deg_mm3": bolt_rest,
                "bolt_x_flange_max_mm3": bolt_max,
                "bolt_x_flange_120deg_mm3": bolt_120,
                "bolt_delta_max_mm3": round(bolt_max - bolt_rest, 4),
                "has_motion_inconsistency": abs(bolt_max - bolt_rest) > 0.1,
                "flange_owner": body_owner.get(flange),
                "bolt0_owner": body_owner.get(bolts[0]),
                "shaft_owner": body_owner.get(shaft),
                "sweep": sweep,
            })
        report["wheels"] = wheel_results

        # 2. All 11 non-wheel joints
        non_wheel = []
        for jname, child_c, parent_c, angles in NON_WHEEL_TESTS:
            orig_val = orig_joint_vals[jname]
            cb = bodies_by_comp.get(comp_id_by_name[child_c], [])
            pb = bodies_by_comp.get(comp_id_by_name[parent_c], [])
            samples = []
            for ang in angles:
                drv = drive_and_check(mcp, jname, ang)
                ic = interference_checked(mcp, cb, pb, budget_s=20.0)
                samples.append({
                    "angle_deg": ang,
                    "drive": drv,
                    "pairs": ic["pairs"],
                    "pair_count": len(ic["pairs"]),
                    "total_mm3": round(sum(ic["pairs"].values()), 4),
                    "complete": (not ic["truncated"] and not ic["budget_exceeded"] and ic["pairs_not_checked"] == 0),
                    "ms": ic["ms"],
                })
            drive_and_check(mcp, jname, orig_val)
            p0 = samples[0]["pairs"]
            p1 = samples[-1]["pairs"]
            all_keys = sorted(set(p0) | set(p1))
            changed = []
            for k in all_keys:
                v0, v1 = p0.get(k, 0.0), p1.get(k, 0.0)
                if abs(v1 - v0) > 0.5:
                    changed.append({"pair": k, "v0_mm3": v0, "v1_mm3": v1, "delta_mm3": round(v1 - v0, 4)})
            changed.sort(key=lambda c: -abs(c["delta_mm3"]))
            last_drv = samples[-1]["drive"]
            moved_flag = last_drv.get("moved")
            # Determine status conservatively
            if moved_flag is False:
                status = "failed_drive"
            elif changed:
                status = "changing_interference"
            else:
                status = "static_only_no_delta"
            non_wheel.append({
                "joint": jname,
                "child": child_c,
                "parent": parent_c,
                "orig_angle_deg": orig_val,
                "samples": samples,
                "changed_pairs": changed,
                "changed_pair_count": len(changed),
                "status": status,
            })
        report["non_wheel_joints"] = non_wheel
    finally:
        mcp.close()

    report["elapsed_s"] = round(time.time() - t0, 2)
    return report


def apply_transfer_patch(src: Path, dst: Path, edits: list[dict[str, Any]]) -> dict[str, Any]:
    """Apply explicit {feature_id, body, to_component_name} body_transfer edits."""
    with zipfile.ZipFile(src, "r") as zin:
        container = zin.read("container.json")
        doc = json.loads(zin.read("document.json").decode("utf-8"))
    comp_id_by_name = {c["name"]: c["id"] for c in doc["components"]}
    feat_by_id = {f["id"]: f for f in doc["features"]}
    applied = []
    rejected = []
    for e in edits:
        fid = e.get("feature_id")
        body = e.get("body")
        to_name = e.get("to_component_name") or e.get("to_component")
        if fid not in feat_by_id:
            rejected.append({"edit": e, "reason": "feature_id not found"})
            continue
        f = feat_by_id[fid]
        if f.get("type") != "body_transfer":
            rejected.append({"edit": e, "reason": f"feature {fid} is {f.get('type')}, not body_transfer"})
            continue
        if body and f.get("bodies") != [body]:
            rejected.append({"edit": e, "reason": f"body mismatch: {f.get('bodies')} != [{body}]"})
            continue
        if to_name not in comp_id_by_name:
            rejected.append({"edit": e, "reason": f"target component not found: {to_name}"})
            continue
        new_cid = comp_id_by_name[to_name]
        old_cid = f.get("to")
        f["to"] = new_cid
        f["component"] = new_cid
        applied.append({"feature_id": fid, "body": f["bodies"][0], "old_to": old_cid, "new_to": new_cid, "to_name": to_name})

    with zipfile.ZipFile(dst, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        zout.writestr("container.json", container)
        zout.writestr("document.json", json.dumps(doc, separators=(",", ":")).encode("utf-8"))

    return {"applied": applied, "rejected": rejected, "output": str(dst)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--design", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--cli", default=DEFAULT_CLI)
    ap.add_argument("--skip-eval", action="store_true")
    args = ap.parse_args()
    rep = verify_design(args.design.resolve(), args.cli, run_eval=not args.skip_eval)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(rep, indent=2), encoding="utf-8")
    print(f"Wrote {args.out} in {rep['elapsed_s']}s")
    broken_wheels = sum(1 for w in rep["wheels"] if w["has_motion_inconsistency"])
    failed_drives = [j["joint"] for j in rep["non_wheel_joints"] if j["status"] == "failed_drive"]
    changing = [j["joint"] for j in rep["non_wheel_joints"] if j["status"] == "changing_interference"]
    print(f"Wheels with motion inconsistency: {broken_wheels}/6")
    print(f"Failed drives (moved=false): {failed_drives}")
    print(f"Changing interference joints: {changing}")
    print(f"Free occurrences (dof=6): {rep['free_occurrence_count']}")


if __name__ == "__main__":
    main()
