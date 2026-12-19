"""Refresh the public audit snapshot from the adjacent local MotionProof checkout."""
import json
from pathlib import Path
import re
import shutil
import sys

HERE = Path(__file__).resolve().parent
SOURCE = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE.parent / "motionproof"
PUBLIC = HERE / "public"


def read(name):
    return json.loads((SOURCE / name).read_text(encoding="utf-8"))


def select(record, names):
    return {key: record[key] for key in names.split() if key in record}


def write(name, record):
    text = json.dumps(record, ensure_ascii=False, indent=2) + "\n"
    if re.search(r"/Users/|/home/|/private/|SUBQ_API_KEY|Bearer |sk-[a-zA-Z0-9_-]{15,}", text):
        raise ValueError(f"Check {name} for local paths or credentials")
    dest = PUBLIC / name
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(text, encoding="utf-8")


snapshot = read("runs/dashboard_data.json")
data = select(snapshot, "project design generated_at comparison_matrix")
for key in ("baseline_cad", "patched_cad"):
    cad = snapshot.get(key) or {}
    data[key] = select(cad, "wheels non_wheel_joints joint_count feature_count")
    data[key]["eval"] = select(cad.get("eval") or {}, "bodies_total bodies_closed timeline_errors")

data["runs"] = {}
for key in ("full_context", "rag_baseline"):
    run = snapshot["runs"].get(key)
    if run:
        data["runs"][key] = select(run, """
            status model reasoning_effort prompt_tokens cached_tokens output_tokens
            reasoning_tokens elapsed_s est_cost_usd cad_score citation_score findings
        """)

manifest = snapshot.get("specs_manifest") or read("specs/manifest.json")
data["specs_manifest"] = manifest
write("specs/manifest.json", manifest)
write("runs/dashboard_data.json", data)
views = PUBLIC / "assets/views"
views.mkdir(parents=True, exist_ok=True)
for name in ("flange30_before", "flange30_after", "solar30_before", "hero_iso",
             "side", "suspension_closeup", "top", "rear"):
    shutil.copyfile(SOURCE / "assets/views" / (name + ".png"), views / (name + ".png"))
print("Refreshed", data.get("generated_at"), {k: r.get("status") for k, r in data["runs"].items()})
