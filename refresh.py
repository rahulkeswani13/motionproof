"""Refresh the public audit snapshot from the current local audit."""
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
PUBLIC = HERE / "snapshot"


def read(name):
    return json.loads((HERE / name).read_text(encoding="utf-8"))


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
    if not cad:
        data[key] = None
        continue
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

write("dashboard_data.json", data)
print("Refreshed", data.get("generated_at"), {k: r.get("status") for k, r in data["runs"].items()})
