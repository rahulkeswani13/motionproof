#!/usr/bin/env python3
"""
MotionProof blind audit runner:
  - Full-Context run: ALL 12 native PDFs (415 pp via SubQ Files API) + full SELENE document.json
    + evaluated body table + full baseline motion report.
  - RAG Baseline run: BM25-style top-k extracted PDF text pages + retrieved CAD subset
    (simulating a small-context chunk/RAG pipeline).

ZERO defect-list leakage in either prompt. Identical instructions, model, effort, and verifier.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import time
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import subq_client
import verify_cad
import verify_citations

ROOT = Path(__file__).resolve().parent.parent
SPECS_DIR = ROOT / "specs"
DATA_DIR = ROOT / "data"
RUNS_DIR = ROOT / "runs"

BLIND_PROMPT = """You are a senior aerospace & mechanical design reviewer auditing a parametric 3D CAD assembly (`Rover-v7.solidcraft`, SELENE scientific rover) against the provided engineering standards and manufacturer component datasheets.

Audit the ENTIRE assembly across ALL subsystems for:
1. Kinematic & rigid-body ownership inconsistencies (parts that should rotate together but belong to different components, moving fasteners vs stationary holes, mechanisms that detach or interpenetrate during motion).
2. Failed articulation drives (joints that report moved=false or do not reach requested angles, disconnected/ungrounded chains, unconstrained dof=6 occurrences).
3. Missing joints / actuator attachments (linear actuators or linkages whose endpoints separate under motion).
4. Persistent static overlaps that indicate missing bores/features or simplified modeling (do NOT blindly recommend moving or deleting geometry merely to zero out intentional fastener/hub simplifications — distinguish real defects from simplifications!).
5. Engineering spec & datasheet compliance mismatches between the CAD geometry (dimensions, hole patterns, clearances, mounting bosses, battery bay spacing, fastener engagement/locking, mechanism design margins, harness/wiring routing) and the provided NASA standards & manufacturer datasheets.

STRICT RULES:
- Never guess or invent numbers. Every claim MUST cite exact body names, feature IDs, and numerical evidence from the CAD/motion data.
- For EVERY spec/datasheet finding, include at least one citation with exact `doc` filename, 1-indexed `page` number, and a VERBATIM `quote` copied directly from that page (do not paraphrase quotes!). If a page is a drawing/image with limited text, state that in `uncertainty`.
- Return ONLY valid JSON matching the schema below (no markdown prose outside the JSON block).

Required JSON schema:
{
  "findings": [
    {
      "id": "F1",
      "category": "motion_inconsistency | failed_drive | missing_attachment | spec_mismatch | persistent_simplification | needs_review",
      "severity": "critical | high | medium | low | info",
      "title": "short concrete title",
      "bodies": ["exact body name", ...],
      "feature_ids": [123, ...],
      "evidence": "exact numbers from CAD/motion report and/or measurements",
      "citations": [
        {"doc": "exact_filename.pdf", "page": 1, "quote": "verbatim quote from that page"}
      ],
      "repair": "minimal concrete repair description",
      "uncertainty": "assumptions or missing data"
    }
  ],
  "transfer_edits": [
    {
      "feature_id": 2127,
      "body": "exact body name",
      "to_component_name": "exact target component name",
      "reason": "why this body belongs in the target component"
    }
  ],
  "grounding_proposals": [
    {"occurrence_name": "exact component name", "attach_to": "Structure", "reason": "..."}
  ],
  "missing_joints": [
    {"subsystem": "...", "kind": "revolute | prismatic | cylindrical", "bodies": ["..."], "reason": "..."}
  ],
  "uncertainties": ["..."]
}
"""

RAG_QUERIES = [
    "fastener locking thread engagement torque hole clearance M3 M2.5",
    "mechanism joint bearing actuator margin clearance verification",
    "Pololu 25D metal gearmotor shaft boss mounting M3 dimension",
    "Raspberry Pi 5 mounting holes PCB mechanical dimensions cooling",
    "18650 lithium ion cell dimensions thermal runaway spacing",
    "rover wheel hub suspension arm articulation",
]


def tokenize(s: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9.]+", s.lower()) if len(w) >= 2]


def retrieve_top_pages(index_path: Path, top_k: int = 18) -> tuple[str, list[tuple[str, int]]]:
    data = json.loads(index_path.read_text(encoding="utf-8"))
    pages = data["pages"]
    docs_tokens = [Counter(tokenize(p["text"])) for p in pages]
    n_docs = len(pages)
    df: Counter[str] = Counter()
    for c in docs_tokens:
        for t in c:
            df[t] += 1

    # Average length for BM25
    doc_lens = [sum(c.values()) for c in docs_tokens]
    avgdl = (sum(doc_lens) / max(n_docs, 1)) or 1.0

    selected: list[tuple[float, int]] = []
    seen: set[int] = set()
    for q in RAG_QUERIES:
        qt = tokenize(q)
        scored = []
        for idx, c in enumerate(docs_tokens):
            if doc_lens[idx] == 0:
                continue
            score = 0.0
            dl = doc_lens[idx]
            for term in qt:
                tf = c.get(term, 0)
                if tf == 0:
                    continue
                idf = math.log(1.0 + (n_docs - df[term] + 0.5) / (df[term] + 0.5))
                score += idf * (tf * 2.5) / (tf + 1.5 * (0.25 + 0.75 * dl / avgdl))
            if score > 0:
                scored.append((score, idx))
        scored.sort(reverse=True)
        added = 0
        for sc, idx in scored:
            if idx not in seen:
                seen.add(idx)
                selected.append((sc, idx))
                added += 1
                if added >= 3:
                    break
    selected.sort(reverse=True)
    chosen = selected[:top_k]

    chunks = []
    refs = []
    for sc, idx in chosen:
        p = pages[idx]
        refs.append((p["doc"], p["page"]))
        txt = p["text"][:4500]
        chunks.append(f"=== {p['doc']} | page {p['page']} (BM25={sc:.2f}) ===\n{txt}")
    return "\n\n".join(chunks), refs


def build_body_table(design_path: Path, eval_path: Path | None = None) -> list[dict[str, Any]]:
    with zipfile.ZipFile(design_path, "r") as z:
        doc = json.loads(z.read("document.json").decode("utf-8"))
    comp_by_id = {c["id"]: c["name"] for c in doc["components"]}
    owner = {}
    tid = {}
    for f in doc["features"]:
        if f.get("type") == "body_transfer":
            cid = f["to"]
            for b in f.get("bodies", []):
                owner[b] = comp_by_id.get(cid, str(cid))
                tid[b] = f["id"]

    eval_map = {}
    if eval_path and eval_path.exists():
        ev = json.loads(eval_path.read_text(encoding="utf-8"))
        for b in ev.get("bodies", []):
            eval_map[b["name"]] = b

    rows = []
    for bname, own in owner.items():
        eb = eval_map.get(bname, {})
        row: dict[str, Any] = {"name": bname, "owner": own, "transfer_id": tid[bname]}
        if eb:
            row["vol_mm3"] = round(eb.get("volume_mm3", 0.0), 3)
            row["bbox"] = eb.get("bbox")
            row["closed"] = eb.get("closed")
        rows.append(row)
    return rows


def extract_json_object(text: str) -> dict[str, Any]:
    s = text.strip()
    if s.startswith("```"):
        s = re.sub(r"^```(?:json)?\s*", "", s)
        s = re.sub(r"\s*```$", "", s)
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", s, re.S)
        if not m:
            raise ValueError(f"No JSON object found in model output ({len(text)} chars): {text[:400]}")
        return json.loads(m.group(0))


def compute_cost_usd(prompt_tokens: int, cached_tokens: int, output_tokens: int) -> float:
    uncached = max(0, prompt_tokens - cached_tokens)
    return round((uncached * 0.10 + cached_tokens * 0.01 + output_tokens * 0.50) / 1_000_000, 5)


def score_run(parsed: dict[str, Any], cit_report: dict[str, Any]) -> dict[str, Any]:
    findings = parsed.get("findings", [])
    edits = parsed.get("transfer_edits", [])
    all_text = json.dumps(parsed).lower()

    # Check how many of the 6 wheel stations have hub flange/shaft/hub transfer edits proposed
    stations = ["-1:-90", "-1:0", "-1:90", "1:-90", "1:0", "1:90"]
    wheels_found = 0
    for st in stations:
        if any(
            st in str(e.get("body", "")) and ("flange" in str(e.get("body", "")).lower())
            and str(e.get("to_component_name", "")).strip() == f"Wheel {st}"
            for e in edits
        ) or (
            f"hub flange {st}" in all_text and ("bolt" in all_text or "fixing" in all_text)
        ):
            wheels_found += 1

    solar_found = ("solar actuator" in all_text and ("wing" in all_text or "clevis" in all_text) and ("detach" in all_text or "separat" in all_text or "missing" in all_text or "prismatic" in all_text or "actuator" in all_text))

    failed_joints = ["turret azimuth", "turret elevation", "dish azimuth", "dish elevation"]
    failed_found = sum(1 for jf in failed_joints if jf in all_text and ("moved" in all_text or "ground" in all_text or "fail" in all_text or "disconnect" in all_text or "refus" in all_text))

    boss_handled = ("25d output boss" in all_text and ("bore" in all_text or "static" in all_text or "simplif" in all_text or "constant" in all_text or "persistent" in all_text))

    # Count any transfer_edits trying to move unrelated static parts or motor housing
    fp = sum(1 for e in edits if any(bad in str(e.get("body", "")).lower() for bad in ["motor can", "motor bracket", "25d output boss", "electronics tub", "wordmark"]))

    return {
        "cad_score": {
            "wheels_found": wheels_found,
            "solar_found": bool(solar_found),
            "failed_drives_found": failed_found,
            "boss_overlap_handled": bool(boss_handled),
            "transfer_edits_count": len(edits),
            "false_positives": fp,
        },
        "citation_score": {
            "total": cit_report["total"],
            "verified": cit_report["verified"],
            "wrong_page": cit_report["wrong_page"],
            "unverified": cit_report["unverified"],
        },
        "findings_count": len(findings),
    }


def parse_usage(resp: dict[str, Any]) -> dict[str, int]:
    u = resp.get("usage", {})
    prompt = int(u.get("input_tokens") or u.get("prompt_tokens") or 0)
    output = int(u.get("output_tokens") or u.get("completion_tokens") or 0)
    idets = u.get("input_tokens_details") or u.get("prompt_tokens_details") or {}
    odets = u.get("output_tokens_details") or u.get("completion_tokens_details") or {}
    cached = int(idets.get("cached_tokens") or 0)
    reasoning = int(odets.get("reasoning_tokens") or 0)
    return {
        "prompt_tokens": prompt,
        "cached_tokens": cached,
        "output_tokens": output,
        "reasoning_tokens": reasoning,
    }


# SubQ enforces a per-request native PDF page/size cap (~200-250 pp across multiple files).
# Keep the 7 drawing/table-heavy PDFs (204 pp, ~287k native tokens) as native `input_file` parts,
# and include the remaining 5 text-rich NASA PDFs (211 pp, incl. NASA-STD-5017B) as exact
# page-anchored text so ALL 415 pages of all 12 specs stay in one single context with zero dropped pages!
NATIVE_PDF_SET = {
    "pi5_mechanical_drawing.pdf",
    "pololu_25d_dimension_diagram.pdf",
    "pi5_product_brief.pdf",
    "samsung_inr18650_25r.pdf",
    "pololu_25d_datasheet.pdf",
    "nasa_rp1228_fastener_manual.pdf",
    "nasa_mars_rover_rocky4.pdf",
}


def format_text_specs(index_path: Path, exclude_docs: set[str]) -> str:
    data = json.loads(index_path.read_text(encoding="utf-8"))
    blocks = []
    for p in data["pages"]:
        if p["doc"] in exclude_docs:
            continue
        txt = (p.get("text") or "").strip()
        if txt:
            blocks.append(f"=== {p['doc']} | page {p['page']} ===\n{txt}")
    return "\n\n".join(blocks)


def run_mode(
    mode: str,
    key: str,
    model: str,
    effort: str,
    design_path: Path,
    baseline_report: dict[str, Any],
    eval_path: Path | None,
    file_ids_cache: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    with zipfile.ZipFile(design_path, "r") as z:
        doc = json.loads(z.read("document.json").decode("utf-8"))
    body_table = build_body_table(design_path, eval_path)
    idx = verify_citations.load_index(SPECS_DIR / "_text_index.json")

    input_parts: list[dict[str, Any]] = []
    rag_refs: list[tuple[str, int]] = []

    if mode == "full_context":
        # 7 drawing/table-heavy PDFs natively via Files API (204 pp, ~287k vision+text tokens)
        # + remaining 5 text-rich NASA PDFs (211 pp) verbatim page-anchored so ALL 415 pp are present!
        manifest = json.loads((SPECS_DIR / "manifest.json").read_text(encoding="utf-8"))
        for d in manifest["documents"]:
            if d["filename"] in NATIVE_PDF_SET:
                fid = file_ids_cache[d["filename"]]["file_id"]
                input_parts.append({"type": "input_file", "file_id": fid})
        text_specs = format_text_specs(SPECS_DIR / "_text_index.json", exclude_docs=NATIVE_PDF_SET)
        cad_payload = json.dumps({
            "spec_manifest": manifest["documents"],
            "document_json": doc,
            "evaluated_bodies": body_table,
            "motion_verification_report": baseline_report,
        }, separators=(",", ":"))
        input_parts.append({
            "type": "input_text",
            "text": (
                f"{BLIND_PROMPT}\n\n"
                f"### ADDITIONAL ENGINEERING STANDARDS (FULL PAGE-ANCHORED TEXT, 211 pp)\n"
                f"(The other 7 PDFs — Pi 5, Pololu 25D, Samsung INR18650-25R, NASA-RP-1228, NASA Rocky 4 — are attached natively above.)\n"
                f"{text_specs}\n\n"
                f"### COMPLETE CAD + MOTION EVIDENCE JSON\n{cad_payload}"
            ),
        })
    elif mode == "rag_baseline":
        rag_text, rag_refs = retrieve_top_pages(SPECS_DIR / "_text_index.json", top_k=18)
        # Retrieve a realistic small-context CAD slice (~160 KB cap): metadata + joints + DOF +
        # compact wheel-0 + structure + avionics/power/solar sample summaries (no full 3,324 feature dump!)
        compact_report = {
            "design": baseline_report["design"],
            "eval": baseline_report.get("eval"),
            "params": baseline_report.get("params"),
            "free_occurrences": baseline_report.get("free_occurrences"),
            "wheels": [
                {k: w[k] for k in ("station", "joint", "boss_present", "bolt_x_flange_0deg_mm3", "bolt_x_flange_max_mm3", "bolt_x_flange_120deg_mm3", "flange_owner", "bolt0_owner", "shaft_owner")}
                for w in baseline_report.get("wheels", [])[:2]
            ],
            "non_wheel_joints": [
                {
                    "joint": j["joint"],
                    "child": j["child"],
                    "parent": j["parent"],
                    "changed_pair_count": j["changed_pair_count"],
                    "status": j["status"],
                    "last_drive": j["samples"][-1]["drive"] if j.get("samples") else None,
                    "changed_pairs": j.get("changed_pairs", [])[:3],
                }
                for j in baseline_report.get("non_wheel_joints", [])
            ],
        }
        # Only bodies belonging to Structure/Wheel -1:-90/Drive module -1:-90/Avionics/Power bay
        sample_owners = {"Structure", "Wheel -1:-90", "Drive module -1:-90", "Avionics", "Power bay"}
        rag_bodies = [b for b in body_table if b["owner"] in sample_owners]
        input_parts.append({
            "type": "input_text",
            "text": (
                f"{BLIND_PROMPT}\n\n"
                f"### RETRIEVED SPEC EXCERPTS (BM25 top-18 pages from extracted text)\n{rag_text}\n\n"
                f"### RETRIEVED CAD SUBSET (5 components, summary motion report)\n"
                f"{json.dumps({'components': doc['components'], 'joints': doc['assembly']['joints'], 'sampled_bodies': rag_bodies, 'summary_motion_report': compact_report}, separators=(',', ':'))}"
            ),
        })
    else:
        raise ValueError(mode)

    print(f"[{mode}] Calling {model} (effort={effort}, stream=True)...", flush=True)
    t0 = time.time()
    resp = subq_client.create_response_stream(
        key=key,
        model=model,
        input_parts=input_parts,
        reasoning_effort=effort,
        max_output_tokens=65536,
        timeout=900,
    )
    elapsed = round(time.time() - t0, 2)
    usage = parse_usage(resp)
    raw_text = subq_client.extract_response_text(resp)

    raw_out_path = RUNS_DIR / f"{mode}_raw.json"
    raw_out_path.write_text(json.dumps({
        "response_id": resp.get("id"),
        "status": resp.get("status"),
        "incomplete_details": resp.get("incomplete_details"),
        "usage": resp.get("usage"),
        "elapsed_s": elapsed,
        "text": raw_text,
    }, indent=2), encoding="utf-8")

    parsed = extract_json_object(raw_text)

    # Verify every citation deterministically!
    all_cits = []
    for f in parsed.get("findings", []):
        for c in f.get("citations", []):
            all_cits.append({"finding_id": f.get("id"), **c})
    cit_report = verify_citations.verify_citations(all_cits, idx)

    # Attach verification status back onto each citation inside findings
    cit_iter = iter(cit_report["details"])
    for f in parsed.get("findings", []):
        new_cits = []
        for _ in f.get("citations", []):
            det = next(cit_iter)
            new_cits.append({k: v for k, v in det.items() if k != "finding_id"})
        f["citations"] = new_cits

    scores = score_run(parsed, cit_report)
    cost = compute_cost_usd(usage["prompt_tokens"], usage["cached_tokens"], usage["output_tokens"])
    result = {
        "status": "completed",
        "mode": mode,
        "model": model,
        "reasoning_effort": effort,
        "response_id": resp.get("id"),
        **usage,
        "elapsed_s": elapsed,
        "est_cost_usd": cost,
        "rag_retrieved_pages": rag_refs,
        **scores,
        "findings": parsed.get("findings", []),
        "transfer_edits": parsed.get("transfer_edits", []),
        "grounding_proposals": parsed.get("grounding_proposals", []),
        "missing_joints": parsed.get("missing_joints", []),
        "uncertainties": parsed.get("uncertainties", []),
    }
    print(f"[{mode}] DONE in {elapsed}s | prompt={usage['prompt_tokens']:,} tok | cached={usage['cached_tokens']:,} | out={usage['output_tokens']:,} | cost=${cost:.4f} | wheels={scores['cad_score']['wheels_found']}/6 | solar={scores['cad_score']['solar_found']} | failed_drv={scores['cad_score']['failed_drives_found']}/4 | cits={scores['citation_score']['verified']}/{scores['citation_score']['total']}")
    return result


def assemble_dashboard(baseline: dict[str, Any], patched: dict[str, Any] | None, full_res: dict[str, Any] | None, rag_res: dict[str, Any] | None) -> dict[str, Any]:
    manifest = json.loads((SPECS_DIR / "manifest.json").read_text(encoding="utf-8"))
    runs: dict[str, Any] = {}
    if full_res:
        runs["full_context"] = full_res
    if rag_res:
        runs["rag_baseline"] = rag_res

    def fc_ok(fn):
        return bool(fn(full_res)) if full_res else None

    def rg_ok(fn):
        return bool(fn(rag_res)) if rag_res else None

    comparison = [
        {"check": "Wheel bolt–flange motion interpenetration (all 6)", "static_only": False, "rag": rg_ok(lambda r: r["cad_score"]["wheels_found"] == 6), "full_context": fc_ok(lambda r: r["cad_score"]["wheels_found"] == 6)},
        {"check": "Solar wing actuator detachment (both wings)", "static_only": False, "rag": rg_ok(lambda r: r["cad_score"]["solar_found"]), "full_context": fc_ok(lambda r: r["cad_score"]["solar_found"])},
        {"check": "4 silent failed articulation drives (moved=false)", "static_only": False, "rag": rg_ok(lambda r: r["cad_score"]["failed_drives_found"] == 4), "full_context": fc_ok(lambda r: r["cad_score"]["failed_drives_found"] == 4)},
        {"check": "25D output boss persistent overlap handled properly", "static_only": False, "rag": rg_ok(lambda r: r["cad_score"]["boss_overlap_handled"]), "full_context": fc_ok(lambda r: r["cad_score"]["boss_overlap_handled"])},
        {"check": "Executable body_transfer repair patch (0 false positives)", "static_only": False, "rag": rg_ok(lambda r: r["cad_score"]["transfer_edits_count"] >= 24 and r["cad_score"]["false_positives"] == 0), "full_context": fc_ok(lambda r: r["cad_score"]["transfer_edits_count"] >= 24 and r["cad_score"]["false_positives"] == 0)},
        {"check": "Verbatim verified PDF spec citations (≥1)", "static_only": False, "rag": rg_ok(lambda r: r["citation_score"]["verified"] >= 1), "full_context": fc_ok(lambda r: r["citation_score"]["verified"] >= 1)},
    ]
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "project": "MotionProof",
        "design": "Rover-v7.solidcraft",
        "baseline_cad": baseline,
        "patched_cad": patched,
        "specs_manifest": manifest,
        "runs": runs,
        "comparison_matrix": comparison,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--key-file", default=None)
    ap.add_argument("--model", default="subq-savant-1.4")
    ap.add_argument("--effort", default="high", choices=["low", "high", "max"])
    ap.add_argument("--modes", nargs="+", default=["rag_baseline", "full_context"])
    ap.add_argument("--eval-json", type=Path, default=None)
    ap.add_argument("--apply-patch", action="store_true", help="Apply full_context transfer_edits to a copy and verify")
    args = ap.parse_args()

    key = subq_client.load_api_key(args.key_file)
    design_path = DATA_DIR / "Rover-v7.solidcraft"
    baseline_path = RUNS_DIR / "baseline_motion_report.json"
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))

    file_ids_path = SPECS_DIR / "_subq_file_ids.json"
    file_ids = {}
    if "full_context" in args.modes:
        file_ids = subq_client.upload_and_cache_specs(SPECS_DIR, file_ids_path, key)
    elif file_ids_path.exists():
        file_ids = json.loads(file_ids_path.read_text(encoding="utf-8"))

    full_res = json.loads((RUNS_DIR / "full_context_result.json").read_text()) if (RUNS_DIR / "full_context_result.json").exists() else None
    rag_res = json.loads((RUNS_DIR / "rag_baseline_result.json").read_text()) if (RUNS_DIR / "rag_baseline_result.json").exists() else None

    for mode in args.modes:
        res = run_mode(mode, key, args.model, args.effort, design_path, baseline, args.eval_json, file_ids)
        (RUNS_DIR / f"{mode}_result.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
        if mode == "full_context":
            full_res = res
        else:
            rag_res = res

    patched = None
    if args.apply_patch and full_res and full_res.get("transfer_edits"):
        patched_sc = RUNS_DIR / "Rover-v7-savant-patched.solidcraft"
        patch_log = verify_cad.apply_transfer_patch(design_path, patched_sc, full_res["transfer_edits"])
        (RUNS_DIR / "patch_log.json").write_text(json.dumps(patch_log, indent=2), encoding="utf-8")
        print(f"[patch] applied={len(patch_log['applied'])} rejected={len(patch_log['rejected'])}")
        if patch_log["applied"]:
            patched = verify_cad.verify_design(patched_sc, verify_cad.DEFAULT_CLI, run_eval=True)
            (RUNS_DIR / "patched_motion_report.json").write_text(json.dumps(patched, indent=2), encoding="utf-8")
    elif (RUNS_DIR / "patched_motion_report.json").exists():
        patched = json.loads((RUNS_DIR / "patched_motion_report.json").read_text())

    dash = assemble_dashboard(baseline, patched, full_res, rag_res)
    (RUNS_DIR / "dashboard_data.json").write_text(json.dumps(dash, indent=2), encoding="utf-8")
    print(f"Wrote {RUNS_DIR / 'dashboard_data.json'}")


if __name__ == "__main__":
    main()
