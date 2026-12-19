# MotionProof

![SubQ Savant 1.4](https://img.shields.io/badge/model-subq--savant--1.4-095fbd)
![Input tokens](https://img.shields.io/badge/context-1%2C165%2C605%20tokens-07775d)
![Verifier](https://img.shields.io/badge/verifier-solidcraft--cli%200.67.1-171a1d)
![License](https://img.shields.io/badge/license-MIT-blue)

**MotionProof audits 3D CAD assemblies for mechanical failures.**

For the SubQ Contextmaxxing Competition, Savant 1.4 reviewed the [SELENE rover’s parametric CAD model](https://github.com/selun3/solidcraft-rover), evaluated geometry and motion traces alongside 12 engineering standards and datasheets in a single context.

**1,395 solids · 3,324 features · 415 pages · 1,165,605 input tokens**

Savant flagged collisions, disconnected joints, actuator failures and specification violations. SolidCraft independently checked the mechanical findings and verified Savant’s follow-up repair to all six wheel flanges. A separate verifier checked the cited PDF pages and quotes.

**[Explore the rover and play all five tests · 25 seconds](https://motionproof-cad.vercel.app)**

## Five motion tests

Each thumbnail opens a five-second MP4. The first four show CAD sweeps. The last illustrates recorded drive responses.

| [![Wheel bolts](assets/demo/wheel_rotation_compare.jpg)](assets/demo/wheel_rotation_compare.mp4) | [![Solar actuator](assets/demo/solar_tilt_detach.jpg)](assets/demo/solar_tilt_detach.mp4) | [![Arm elbow](assets/demo/elbow_clash.jpg)](assets/demo/elbow_clash.mp4) | [![Tool wrist](assets/demo/tool_tilt_clash.jpg)](assets/demo/tool_tilt_clash.mp4) | [![Turret and dish](assets/demo/failed_drives_frozen.jpg)](assets/demo/failed_drives_frozen.mp4) |
| --- | --- | --- | --- | --- |
| **Wheel hubs** | **Solar wing** | **Arm elbow** | **Tool wrist** | **Turret and dish** |
| All six flanges stay still | Eye overlap falls to zero | Overlap grows by 132.3 mm³ | Overlap reaches 2.74× its starting value | All four drives report no movement |

Savant flagged static wrist interference. The moving wrist clip is a separate SolidCraft follow-up. The [solar](assets/demo/solar_tilt_detach_telemetry.json), [elbow](assets/demo/elbow_clash_telemetry.json) and [wrist](assets/demo/tool_tilt_clash_telemetry.json) measurements record overlap at each angle.

## What full context added

1. **Whole-assembly ownership resolution (`3,324` features, `1,395` solids):** Every wheel station separates its `extrude` feature ID (which created the flange) from its `body_transfer` ID (which owns it). Auditing all 6 stations simultaneously requires holding the full `document.json` (`645,165` SubQ tokens) plus evaluated bodies and motion traces at once — our BM25 excerpt slice (`wheels[:2]`, 5 components) identified only **`1/6`** wheels vs. **`6/6`** in full context.
2. **Un-chunked cross-document spec checks (`415` PDF pages):** Keyword retrieval pulled generic torque tables instead of **NASA-STD-5017B §4.17.2 `[DDMR 64]`** (PDF p.49, prohibiting set screws from transmitting shaft torque) and missed **Samsung INR18650-25R** envelope tolerances (p.3, native drawing/table).
3. **The `120°` false-pass trap:** Checking only rest and `120°` endpoints reports `25.918 mm³` at both angles on the untouched rover — missing the `84.823 mm³` interpenetration across `15°–105°`.
4. **Silent failed drives (`moved=false`):** `Turret` and `Dish` joints sit in disconnected chains ungrounded to `Structure`, so a naive Δ-volume check reports `0` change as a false pass.

---

## From finding to verified repair

At 30°, three bolts penetrate a stationary wheel flange. At 120°, they line up with the next holes, so checking only the endpoints misses the fault. After feedback on the rejected first patch, Savant corrected six flange ownership edits. SolidCraft verified **0/6 broken wheels** on the bolt test at five sampled angles.

![Original wheel and reference repair through 120 degrees](assets/demo/wheel_rotation_compare.gif)

The [wheel video](assets/demo/wheel_rotation_compare.mp4) compares the original with a separate **24-edit reference repair** that also moves each shaft, barrel and screw. The dashboard chart measures Savant’s six flange edits.

## Architecture: How SubQ Savant Is Used

```mermaid
flowchart LR
  A["Rover-v7.solidcraft<br/>document.json (645,165 tok)<br/>+ 1,395 evaluated bodies<br/>+ 17-joint motion report"] --> S
  B["7 native PDFs (204 pp)<br/>287,482 vision+text tok<br/>via SubQ Files API"] --> S
  C["5 text-rich NASA PDFs<br/>(211 pp, incl. STD-5017B)<br/>page-anchored text"] --> S
  S["subq-savant-1.4<br/>/v1/responses (SSE stream)<br/>1,165,605 input tokens<br/>99.997% cache hit ($0.0258)"] --> V1["solidcraft-cli 0.67.1<br/>deterministic patch &<br/>0/15/30/60/120° verifier"]
  S --> V2["verify_citations.py<br/>exact page & quote check"]
  V1 -- "R1: 6 wrong extrude IDs rejected" --> R2["Round 2 self-repair<br/>(feedback only, no answer IDs)<br/>1,166,382 tok · 61.5 s"]
  R2 --> V3["6/6 body_transfer applied<br/>0/6 wheels broken · 1,395/1,395 closed"]
```

- **Why 7 native + 5 text PDFs:** SubQ's `/v1/responses` endpoint enforces a ~200–250 page cap across separate native `input_file` parts (`core_7` = 316 pp returned `400`; `204 pp` succeeded). Keeping the 7 drawing/table-heavy PDFs native (`287,482` tokens) and the 5 text-rich NASA PDFs verbatim page-anchored (`211 pp`) preserves **all 415 pages** in one single request with zero dropped pages.
- **Cold vs. Warm economics (empirical):**
  - **Round 1 (`effort=high`, streaming SSE):** `1,165,605` prompt tokens, **`1,165,568` cached (`99.997%`)**, `28,258` output (`22,972` reasoning), `416.30 s`, **`$0.0258`** est. *(warm hit from the retry of our dropped non-streaming attempt)*.
  - **Round 2 (`effort=low`, self-repair):** `1,166,382` prompt tokens, `0` cached *(cache TTL had expired between runs)*, `1,164` output (`571` reasoning), `61.54 s`, **`$0.1172`** est.

---

## Blind Ablation: `rag_baseline` vs. `full_context`

Both runs used the **exact same blind prompt** (zero defect hints, zero answer IDs, zero bug screenshots), same model (`subq-savant-1.4`), `reasoning_effort="high"`, `max_output_tokens=65536`, and the same deterministic verifiers.

| Metric | `rag_baseline` (BM25 top-18 pp + 5 comps) | `full_context` (all 415 pp + full rover) |
|---|---:|---:|
| **Actual `prompt_tokens`** | `38,289` | **`1,165,605`** |
| **Cached tokens** | `0` | **`1,165,568`** (`99.997%`) |
| **Output / reasoning tokens** | `29,798` / `21,311` | `28,258` / `22,972` |
| **Wall time** | `313.05 s` | `416.30 s` |
| **Est. cost (list pricing)** | `$0.0187` | **`$0.0258`** *(warm)* / `$0.1172` *(R2 cold)* |
| **Wheel stations identified & fixed** | `1 / 6` | **`6 / 6`** *(Round 2: `0/6` broken)* |
| **Solar actuator detachment** | `True` *(1 of 4 eyes)* | **`True`** |
| **Silent failed drives (`moved=false`)** | `4 / 4` | **`4 / 4`** |
| **Grounding / missing-joint proposals** | partial | **`10` grounding + `5` missing joints** |
| **Verified citations** | `10 / 10` | **`5 / 6`** *(6th exact match on PDF p.49 vs printed p.48)* |
| **Autonomous Round 2 patch applied** | n/a *(1-wheel slice)* | **`6 / 6` applied (`0` rejected, `0` FP)** |

### Union & Variance Table (Every Real Finding, Clearly Tagged)

| Finding | Source Run | Verification |
|---|---|---|
| All 6 wheel bolt–flange interpenetrations (`25.918 → 84.823 → 25.918 mm³` at `120°`) | **`[Full-Context]`** *(RAG: `1/6`)* | `solidcraft-cli` verified (`6/6 → 0/6`) |
| **NASA-STD-5017B §4.17.2 `[DDMR 64]`:** *"Set screws shall not be used to transmit torque between a shaft and a component mounted on the shaft."* (6 hub grub screws) | **`[Full-Context only]`** | Verbatim PDF p.49 *(printed p.48)* |
| **Samsung INR18650-25R envelope:** CAD `18.6 × 65.2 mm` vs datasheet `18.33 ± 0.07 × 64.85 ± 0.15 mm` | **`[Full-Context only]`** | `2/2` verbatim exact page (p.3) |
| 10 ungrounded fixed subassemblies + 5 missing prismatic/revolute joints | **`[Full-Context]`** | `dof=6` table verified |
| **Solar wing actuator detachment** (`Port` + `Starboard`, `~21.78 mm` separation at `30°`) | **`[Both]`** | `solidcraft-cli` verified |
| **4 silent failed drives** (`Turret az/el`, `Dish az/el`, `moved=false`) | **`[Both]`** | `solidcraft-cli` verified |
| **Elbow link overlap growth** (`+132.34 mm³` per pair at `30°`) | **`[Both]`** | `solidcraft-cli` verified |
| **18650 thermal-runaway spacing** (`1.40 mm` air gap, no barrier) | **`[Both]`** | Verbatim `nasa_li_ion_thermal_runaway.pdf` p.30 |
| **Pololu 25D mounting holes:** CAD `±9.05 mm` (`18.10 mm`) vs datasheet `2 × 8.5 mm = 17.00 mm` — matching the **rear terminal spacing (`18.1 mm`)** instead of front `2×M3` holes (off by `1.10 mm`) | **`[RAG slice only]`** | Verified visually on `pololu_25d_dimension_diagram.pdf` p.1 + CAD bboxes |
| **NASA-RP-1228 edge distance:** wheel flange `4.0 mm` (`1.33D`) vs *"not be less than 1.5D"* (`4.5 mm`) | **`[RAG slice only]`** | Verbatim high-overlap (p.25) |
| **Raspberry Pi 5 cooler floating `1.4 mm`** (no SoC package modeled) | **`[RAG slice only]`** | Verified exact page (`pi5_mechanical_drawing.pdf` p.1) |
| **Coilover upper pin** split across `Structure` and `Drive module` | **`[RAG slice only]`** | CAD ownership verified |
| **Constant `29.15 mm³` `D-shaft × 25D output boss`** (solid boss lacks a bore) | **`[Missed by both at n=1]`** | Verified in `baseline_motion_report.json` |

![Solar wing actuator detached at 30 degrees](assets/views/solar30_before.png)

---

## Honest Limits & Threats to Validity

- **`n=1` variance:** Single runs at default settings show real focus variance — `full_context` won whole-assembly completeness (`6/6` wheels, `NASA-STD-5017B §4.17.2`, `Samsung 25R`), while `rag_baseline` caught `Pololu 25D`, `RP-1228`, and `Pi 5 cooler` inside its smaller slice and scored `10/10` citations vs. `5/6`. In production CAD CI, whole-assembly passes pair best with focused subsystem sweeps.
- **RAG slice scope:** To model a realistic small-context BM25 pipeline, `rag_baseline` received top-18 extracted PDF pages, 5 components, and `wheels[:2]` — which directly explains `1/6` vs `6/6` wheel repairs (while both runs still caught `4/4` failed drives and solar detachment).
- **Motion-symptom input:** Both runs received `motion_verification_report` containing SolidCraft's measured symptom flags; `1.165M` context supplied the full `3,324`-feature graph needed to map all 6 stations' IDs alongside all `415` spec pages simultaneously.
- **`6` autonomous edits vs. `24`-edit reference fix:** Round 1 returned wrong `extrude` IDs (`42, 92, 142, 192, 242, 292`) and was cleanly rejected (`applied=0, rejected=6`). Round 2 fixed all 6 `body_transfer` IDs (`2127, 2210, 2293, 2376, 2459, 2542`), leaving the shaft, clamping barrel, and grub screw inside `Drive module`. Moving all 4 rotating bodies per wheel (`24` edits) is shown separately in the video/slider reference fix.
- **Material & solver notes:** Evaluated flange material is `Default` — all reported volumes are **geometric interpenetration**, not physical aluminum shear. On `F4`/`F6`, Savant speculated overlap blocked turret/dish elevation; SolidCraft's solver returned `unconnected` / `moved=false`.
- **Cache TTL:** Round 1 hit `99.997%` cache (`$0.0258`); Round 2 missed cache (`cached=0`, `$0.1172`) because `subq_client.py` didn't set `prompt_cache_key` / `x-session-id` across the elapsed interval.

---

## Committed Receipts & SHA-256s

All recorded audit outputs, citation statuses, Round 1/Round 2 metrics, and baseline/patched verification sweeps are committed in **[`snapshot/dashboard_data.json`](snapshot/dashboard_data.json)** (sanitized — zero API keys, zero raw responses, zero local paths).

| Artifact | SHA-256 |
|---|---|
| `Rover-v7.solidcraft` *(untouched baseline)* | `fcb08540b1db08325f366fd0ff235f84f66d96406961482736bc097d7248c6d6` |
| `Rover-v7-savant-patched.solidcraft` *(Round 2, 6 edits, `0/6` broken)* | `c8a2956b92cce6e11e05f95d6b2f4780114790e4fefd7b0a313f2fcb1ce6ffba` |

---

## Run It Yourself

### Prerequisites
- Python 3.9+ (stdlib only for API client & server; `pypdf` for PDF text indexing)
- [`uv`](https://docs.astral.sh/uv/) + `uvx solidcraft` (`solidcraft-cli 0.67.1`, ~15 s eval, peak RSS 1.89 GiB, 0 swaps on an 8 GB Apple Silicon Mac)
- SubQ API key (`export SUBQ_API_KEY=...`)

```bash
# 1. Fetch official spec PDFs (manufacturer PDFs are .gitignored; NASA PDFs are public domain)
python3 scripts/fetch_specs.py

# 2. Verify SELENE baseline CAD & motion
python3 src/verify_cad.py --design data/Rover-v7.solidcraft --out runs/baseline_motion_report.json

# 3. Run blind RAG vs. Full-Context ablation + Round 2 self-repair
python3 src/run_audit.py --modes rag_baseline --effort high --eval-json data/eval_out.json
python3 src/run_audit.py --modes full_context --effort high --apply-patch --eval-json data/eval_out.json
python3 src/run_repair_round.py

# 4. Launch local dashboard (or build sanitized dist/ for Vercel)
python3 src/serve.py          # http://127.0.0.1:8787
python3 scripts/build_static.py
```

## Repo Layout
```text
motionproof/
├── data/Rover-v7.solidcraft      # Untouched SELENE fixture (MIT/Apache-2.0)
├── specs/manifest.json           # SHA-256 manifest of 12 real engineering PDFs (415 pp)
├── snapshot/dashboard_data.json  # Committed sanitized audit receipts & comparison matrix
├── src/                          # Verifier, citation checker, SubQ SSE client, ablation & server
├── ui/                           # Zero-build interactive dashboard (light/dark themes)
├── scripts/                      # fetch_specs.py, build_static.py, make_demo_video.py, make_extra_videos.py
└── assets/                       # Rendered views, five motion clips and sweep telemetry
```

## Credits & Licenses
- **MotionProof:** MIT License ([LICENSE](LICENSE))
- **SELENE Rover CAD model:** [`selun3/solidcraft-rover`](https://github.com/selun3/solidcraft-rover) (MIT OR Apache-2.0)
- **CAD engine:** [SolidCraft](https://github.com/tangency-labs/solidcraft) (`solidcraft-cli 0.67.1`, MIT OR Apache-2.0)
- **Standards:** NASA Technical Reports Server (`ntrs.nasa.gov`, U.S. government public domain). Manufacturer datasheets fetched via `scripts/fetch_specs.py` remain copyright of their respective owners.

Built for **Subquadratic's Contextmaxxing Competition** — `@subquadratic` `#BuiltWithSavant` `#contest`.
