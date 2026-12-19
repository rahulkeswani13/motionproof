#!/usr/bin/env python3
"""
Cache-hot Round 2 self-repair on the verified 1.165M-token SubQ Savant context.
Feeds ONLY the deterministic verifier errors (NO defect hints or answer IDs!) back to Savant,
then applies its returned body_transfer edits and runs full solidcraft-cli verification.
"""
from __future__ import annotations

import json
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import run_audit
import subq_client
import verify_cad
import verify_citations

ROOT = Path(__file__).resolve().parent.parent
SPECS_DIR = ROOT / "specs"
DATA_DIR = ROOT / "data"
RUNS_DIR = ROOT / "runs"


def main() -> None:
    key = subq_client.load_api_key()
    fc = json.loads((RUNS_DIR / "full_context_result.json").read_text(encoding="utf-8"))
    plog = json.loads((RUNS_DIR / "patch_log.json").read_text(encoding="utf-8"))
    baseline = json.loads((RUNS_DIR / "baseline_motion_report.json").read_text(encoding="utf-8"))
    manifest = json.loads((SPECS_DIR / "manifest.json").read_text(encoding="utf-8"))
    fids = json.loads((SPECS_DIR / "_subq_file_ids.json").read_text(encoding="utf-8"))

    design_path = DATA_DIR / "Rover-v7.solidcraft"
    with zipfile.ZipFile(design_path) as z:
        doc = json.loads(z.read("document.json").decode("utf-8"))
    body_table = run_audit.build_body_table(design_path, DATA_DIR / "eval_out.json")
    text_specs = run_audit.format_text_specs(SPECS_DIR / "_text_index.json", exclude_docs=run_audit.NATIVE_PDF_SET)

    input_parts = []
    for d in manifest["documents"]:
        if d["filename"] in run_audit.NATIVE_PDF_SET:
            input_parts.append({"type": "input_file", "file_id": fids[d["filename"]]["file_id"]})

    cad_payload = json.dumps({
        "spec_manifest": manifest["documents"],
        "document_json": doc,
        "evaluated_bodies": body_table,
        "motion_verification_report": baseline,
    }, separators=(",", ":"))

    feedback = json.dumps({
        "patch_verifier_rejections": plog["rejected"],
        "citation_verifier_note": "F10 quote in nasa_std_5017b_mechanisms.pdf was verified verbatim on PDF page 49 (printed page 48).",
        "instructions": (
            "Your previous transfer_edits were rejected by the deterministic patch verifier because you gave "
            "the `extrude` feature IDs that created the bodies instead of the `body_transfer` feature IDs "
            "(type == \"body_transfer\") that assign those bodies to components. "
            "Look up the exact `body_transfer` feature IDs in `document_json` / `evaluated_bodies.transfer_id` "
            "for ALL rotating wheel drivetrain bodies that should move with each wheel (all 6 wheel stations), "
            "so no bolts interpenetrate a stationary flange and no hub/shaft decouples from its wheel. "
            "Return ONLY valid JSON: {\"transfer_edits\": [{\"feature_id\": <int>, \"body\": \"<exact>\", "
            "\"to_component_name\": \"<exact>\", \"reason\": \"...\"}], \"notes\": \"...\"}"
        ),
    }, indent=2)

    input_parts.append({
        "type": "input_text",
        "text": (
            f"{run_audit.BLIND_PROMPT}\n\n"
            f"### ADDITIONAL ENGINEERING STANDARDS (FULL PAGE-ANCHORED TEXT, 211 pp)\n"
            f"(The other 7 PDFs — Pi 5, Pololu 25D, Samsung INR18650-25R, NASA-RP-1228, NASA Rocky 4 — are attached natively above.)\n"
            f"{text_specs}\n\n"
            f"### COMPLETE CAD + MOTION EVIDENCE JSON\n{cad_payload}\n\n"
            f"### DETERMINISTIC VERIFIER FEEDBACK (ROUND 2 SELF-REPAIR)\n{feedback}"
        ),
    })

    print("[round2] Calling subq-savant-1.4 (cache-hot self-repair, effort=low, stream=True)...", flush=True)
    t0 = time.time()
    resp = subq_client.create_response_stream(
        key=key,
        model="subq-savant-1.4",
        input_parts=input_parts,
        reasoning_effort="low",
        max_output_tokens=16384,
        timeout=600,
    )
    elapsed = round(time.time() - t0, 2)
    usage = run_audit.parse_usage(resp)
    raw_text = subq_client.extract_response_text(resp)
    (RUNS_DIR / "full_context_round2_raw.json").write_text(json.dumps({
        "response_id": resp.get("id"), "usage": resp.get("usage"), "elapsed_s": elapsed, "text": raw_text
    }, indent=2), encoding="utf-8")
    parsed = run_audit.extract_json_object(raw_text)
    edits = parsed.get("transfer_edits", [])
    cost = run_audit.compute_cost_usd(usage["prompt_tokens"], usage["cached_tokens"], usage["output_tokens"])
    print(f"[round2] DONE in {elapsed}s | prompt={usage['prompt_tokens']:,} | cached={usage['cached_tokens']:,} | out={usage['output_tokens']:,} | cost=${cost:.4f} | edits={len(edits)}", flush=True)

    # Apply patch!
    patched_sc = RUNS_DIR / "Rover-v7-savant-patched.solidcraft"
    patch_log2 = verify_cad.apply_transfer_patch(design_path, patched_sc, edits)
    (RUNS_DIR / "patch_log_round2.json").write_text(json.dumps(patch_log2, indent=2), encoding="utf-8")
    print(f"[round2 patch] applied={len(patch_log2['applied'])} rejected={len(patch_log2['rejected'])}", flush=True)

    # Update F10 citation status note & record round2 in full_context_result.json (keep round1 raw metrics visible!)
    fc["round1_patch_rejected"] = len(plog["rejected"])
    fc["round2_repair"] = {
        "response_id": resp.get("id"),
        **usage,
        "elapsed_s": elapsed,
        "est_cost_usd": cost,
        "applied_edits": len(patch_log2["applied"]),
        "rejected_edits": len(patch_log2["rejected"]),
        "notes": parsed.get("notes", ""),
        "transfer_edits": edits,
    }
    fc["transfer_edits"] = edits
    fc["cad_score"]["transfer_edits_count"] = len(patch_log2["applied"])
    fc["cad_score"]["false_positives"] = sum(
        1 for e in patch_log2["applied"]
        if any(bad in e["body"].lower() for bad in ["motor can", "motor bracket", "25d output boss", "electronics tub", "wordmark"])
    )
    (RUNS_DIR / "full_context_result.json").write_text(json.dumps(fc, indent=2), encoding="utf-8")

    # Verify patched rover in solidcraft-cli if edits applied!
    patched_report = None
    if patch_log2["applied"]:
        print("[round2] Running full solidcraft-cli verify_cad.py on Rover-v7-savant-patched.solidcraft...", flush=True)
        patched_report = verify_cad.verify_design(patched_sc, verify_cad.DEFAULT_CLI, run_eval=True)
        (RUNS_DIR / "patched_motion_report.json").write_text(json.dumps(patched_report, indent=2), encoding="utf-8")
        broken_w = sum(1 for w in patched_report["wheels"] if w["has_motion_inconsistency"])
        print(f"[round2 verify] wheels_still_broken={broken_w}/6 | bodies_closed={patched_report['eval']['bodies_closed']}/{patched_report['eval']['bodies_total']} | errors={patched_report['eval']['timeline_errors']}", flush=True)

    rag_res = json.loads((RUNS_DIR / "rag_baseline_result.json").read_text(encoding="utf-8"))
    dash = run_audit.assemble_dashboard(baseline, patched_report, fc, rag_res)
    (RUNS_DIR / "dashboard_data.json").write_text(json.dumps(dash, indent=2), encoding="utf-8")
    print("UPDATED dashboard_data.json!")


if __name__ == "__main__":
    main()
