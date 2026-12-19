# MotionProof

MotionProof audits the SELENE rover against 12 engineering documents (415 pages). Explore how the three-bolt wheel pattern can hide a motion defect at 120°. The dashboard shows recorded results for all 17 joints, the exact body pairs that changed, and citations linked to their sources.

## How Savant is used

[The audit](src/run_audit.py) sends SubQ Savant the rover assembly, feature history, body ownership, motion measurements and engineering references together. Seven PDFs are native attachments. The other five are supplied as text with page numbers. The retrieval baseline uses the same model with a smaller CAD excerpt and 18 pages selected by BM25.

[SolidCraft checks](src/verify_cad.py) measure interference while driving joints and validate proposed changes on a copy. The [citation checker](src/verify_citations.py) distinguishes exact matches, high word overlap, wrong pages and unresolved quotations. The scoreboard uses heuristics to count what each model run found. An edit proposal alone does not demonstrate a successful repair. The viewer labels reference values when a measured patch report is unavailable.

## View the recorded audit

Run `python3 src/serve.py` and open http://127.0.0.1:8787/. A clean checkout uses the committed [snapshot](snapshot/dashboard_data.json). Local audit reports take precedence when available. No API key is required to view results.

For Vercel, import the repository root with the **Other** preset and use the settings in [vercel.json](vercel.json). The command `python3 scripts/build_static.py` generates `dist/` using only the viewer, selected images, specification manifest and reviewed snapshot. PDFs open at their original sources. No Vercel environment variables are needed.

## Run a new audit locally

Use Python 3.10+, pypdf and SolidCraft CLI. Set `SOLIDCRAFT_CLI` to the executable if it is outside the default macOS cache. The PDF download and indexing steps prepare files on your own machine.

```sh
python3 -m pip install pypdf
python3 scripts/fetch_specs.py
python3 scripts/index_specs.py
"${SOLIDCRAFT_CLI:-$HOME/Library/Caches/solidcraft/cli/0.67.1/solidcraft-cli}" eval --in data/Rover-v7.solidcraft --json-out data/eval_out.json
python3 src/verify_cad.py --design data/Rover-v7.solidcraft --out runs/baseline_motion_report.json
```

Set `SUBQ_API_KEY` privately in your shell. The next command sends the selected CAD and specification inputs to SubQ and may incur charges. It tests proposed edits on a separate copy.

```sh
python3 src/run_audit.py --eval-json data/eval_out.json --apply-patch
python3 refresh.py
python3 scripts/build_static.py
```

Review changes to `snapshot/dashboard_data.json` before committing. The raw runs, credentials, downloaded PDFs and local API caches are excluded from Git. The [manifest](specs/manifest.json) lists the document publishers and source URLs.
