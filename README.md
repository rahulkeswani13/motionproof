# MotionProof

**1,395 solids. 3,324 features. Zero CAD rebuild errors. Yet six wheels drive their bolts straight through stationary hubs, two solar wings detach their actuators, four joints silently refuse to move, and the Pololu 25D motor mounting holes are off by 1.10 mm.**

MotionProof audits a real parametric 3D CAD assembly ([SELENE scientific rover](https://github.com/selun3/solidcraft-rover), MIT/Apache-2.0) against **12 real engineering standards and component datasheets (415 pages)** in a single **1.165M-token SubQ Savant 1.4** pass — then independently verifies every CAD claim with **`solidcraft-cli 0.67.1`** and every PDF quotation with a deterministic page/text verifier.

**Live interactive dashboard:** [motionproof-cad.vercel.app](https://motionproof-cad.vercel.app)

![Animated 0 to 120 degree wheel rotation comparison](assets/demo/wheel_rotation_compare.gif)

*`0° → 120°` comparison (`assets/demo/wheel_rotation_compare.mp4` for X upload). At `30°`, all 3 bolts interpenetrate the red flange (`84.823 mm³`); at `120°`, they land cleanly in the **next** set of holes (false pass!) while the cyan D-shaft stays frozen. Right side shows the 24-edit full drivetrain fix (`Δ = 0.000 mm³`, D-shaft rotates with the wheel); Savant's autonomous Round 2 patch applied the 6 `Hub flange` transfers (`0/6` broken wheels verified).*

![BEFORE vs AFTER wheel hub flange at 30 degrees](assets/views/flange30_side_by_side.png)

> **The `120°` false-pass trap:** On the untouched `Rover-v7.solidcraft`, rotating a wheel `30°` or `60°` drives all three M3 bolts (`r = 1.5 mm`) completely through solid flange material (`25.918 → 84.823 mm³`, **100%** of each shank's `π × 1.5² × 4 = 28.274 mm³` volume). At **`120°`**, the three bolts line up with the *next* set of holes and overlap drops back to `25.918 mm³` — fooling any endpoint-only check.

---

## Why SubQ Savant's 4M-Token Context (and Prompt Caching)

Single-model CAD files are often compact (`Rover-v7`'s `document.json` is 1.58 MB / **645,165** real SubQ tokens). What genuinely requires **>1M tokens** is holding the **entire parametric assembly + all 1,395 evaluated solids + verified motion sweeps + 415 pages of governing engineering standards and component drawings** together in **one** un-chunked request — so the model can catch cross-file, cross-subsystem mismatches that keyword RAG slices out.

- **Exact API input tokens (`full_context` Round 1):** **`1,165,605`** (`1,165,568` cached on retry — **`99.997%` cache hit**, **`$0.0258`** total est. cost!)
  - **7 drawing/table-heavy PDFs natively via SubQ Files API (`204 pp`, `287,482` real vision+text tokens):** `nasa_rp1228_fastener_manual.pdf`, `pololu_25d_datasheet.pdf`, `pololu_25d_dimension_diagram.pdf`, `pi5_mechanical_drawing.pdf`, `pi5_product_brief.pdf`, `samsung_inr18650_25r.pdf`, `nasa_mars_rover_rocky4.pdf`
  - **5 text-rich NASA PDFs as verbatim page-anchored text (`211 pp`, incl. `NASA-STD-5017B`)** *(split respects SubQ's ~200–250 page per-request native PDF cap while keeping **all 415 pages** in one single context)*
  - **Complete `Rover-v7.solidcraft` `document.json` (`645,165` tokens)** + **1,395 evaluated bodies** + **verified 17-joint motion report**
- **Note on material claims:** Evaluated hub flange material is `Default` — all reported volumes represent **geometric interpenetration**, not physical stress/aluminum shear.

---

## Blind Ablation: RAG Baseline vs. Full-Context Savant 1.4

Both runs received the **exact same blind prompt** (zero defect-list leakage, zero hints, zero screenshots of bugs), the **exact same model** (`subq-savant-1.4`), `reasoning_effort="high"`, `max_output_tokens=65536`, and the **exact same deterministic verifiers**.

| Metric | `rag_baseline` (BM25 top-18 PDF pp + 5 comps) | `full_context` (all 415 pp + full rover) |
|---|---:|---:|
| **Actual `prompt_tokens`** | `38,289` | **`1,165,605`** |
| **Cached tokens** | `0` | **`1,165,568`** (`99.997%`) |
| **Output / reasoning tokens** | `29,798` / `21,311` | `28,258` / `22,972` |
| **Wall time** | `313.05 s` | `416.30 s` |
| **Est. cost (SubQ list pricing)** | `$0.0187` | **`$0.0258`** |
| **Wheel stations flagged & repaired** | `1 / 6` *(only the 1 in its slice)* | **`6 / 6`** *(all six!)* |
| **Solar actuator detachment** | `True` *(1 of 4 eyes)* | **`True`** |
| **Silent failed drives (`moved=false`)** | `4 / 4` | **`4 / 4`** |
| **Grounding / missing-joint proposals** | partial | **`10` grounding + `5` missing joints** |
| **Verified citations** | `10 / 10` | **`5 / 6`** *(6th verified verbatim on PDF p.49 vs printed p.48)* |
| **False-positive edits** | `0` | **`0`** |

### Notable findings caught across the two runs
- **All 6 wheel stations (`full_context`):** Wheel fixing M3 bolts in `Wheel` rotate against stationary `Hub flange` in `Drive module` (`25.918 → 84.823 → 25.918 mm³` at `120°`).
- **NASA-STD-5017B §4.17.2 `[DDMR 64]` (PDF p.49, *missed by RAG*):** *"Set screws shall not be used to transmit torque between a shaft and a component mounted on the shaft."* — directly violated by all 6 `Hub grub screw`s.
- **Samsung INR18650-25R datasheet (p.3, `2/2` verbatim exact page, *missed by RAG*):** CAD models cells at `18.6 × 65.2 mm` vs. datasheet `18.33 ± 0.07 × 64.85 ± 0.15 mm`.
- **18650 thermal-runaway spacing (`nasa_li_ion_thermal_runaway.pdf` p.30, *both runs*):** `1.40 mm` air gap between adjacent cells with no radiant/propagation barrier.
- **Pololu 25D mounting holes (`pololu_25d_dimension_diagram.pdf` p.1, verified visually, *caught by RAG*):** CAD places `Motor face M3` holes at **`±9.05 mm` (`18.10 mm` spacing)** — matching the **rear motor-terminal spacing (`18.1 mm`)** on the drawing instead of the front **`2×M3` mounting holes (`2 × 8.5 mm = 17.0 mm`)**, off by **`1.10 mm`**.
- **NASA-RP-1228 edge distance (p.25, *caught by RAG*):** Wheel flange edge distance is `4.0 mm` (`1.33D`) vs. *"The minimum edge distance should not be less than 1.5D."* (`4.5 mm`).
- **4 silent failed drives (`moved=false`, *both runs*):** `Turret azimuth`, `Turret elevation`, `Dish azimuth`, and `Dish elevation` sit in disconnected chains ungrounded to `Structure`, so a naive Δ-volume check falsely passes them.
- **Solar wing actuator detachment (`Port` + `Starboard`):** At `30°` tilt, the actuator rod/eye detach from the wing clevis by `~21.78 mm` (zero prismatic joint defined).

![Solar wing actuator detached at 30 degrees](assets/views/solar30_before.png)

---

## Deterministic Self-Repair Loop & Honest Patch Accounting

1. **Round 1 (`effort=high`):** Savant returned 6 `transfer_edits` referencing the **`extrude` feature IDs** (`42, 92, 142, 192, 242, 292`) that *created* `Hub flange` rather than the **`body_transfer` IDs** that *assign* ownership. Our deterministic verifier rejected all 6 (`applied=0, rejected=6`, zero silent corruption).
2. **Round 2 (`effort=low`, `1,166,382` prompt tokens, `61.54 s`, `$0.1172` — note cache had expired by Round 2):** Fed *only* the verifier rejection messages (no answer IDs!). Savant looked up the exact `body_transfer` IDs (`2127, 2210, 2293, 2376, 2459, 2542`), **`applied=6, rejected=0`**.
3. **Full `solidcraft-cli 0.67.1` re-verification of `Rover-v7-savant-patched.solidcraft`:**
   - **`wheels_still_broken`: `0 / 6`** (down from **`6 / 6`** — all 6 wheels hold flat at `25.918 mm³`, `Δ = 0.000 mm³` across `0°/15°/30°/60°/120°`)
   - **`bodies_closed`: `1,395 / 1,395`**, **`timeline_errors`: `0`**
   - *Important nuance:* Savant's autonomous 6-edit patch moved the 6 **`Hub flange`s**, leaving the `4mm D output shaft`, `Clamping hub barrel`, and `Hub grub screw` inside `Drive module`. A complete drivetrain repair also moves those 3 bodies per station (**24 edits** — verified separately and pictured in `flange30_after.png`, where the cyan D-shaft flat also rotates `30°`).
   - *Persistent overlap note:* `4mm D output shaft × 25D output boss = 29.1494 mm³` remains constant before and after across all 6 stations because the solid boss has no bore modeled.

*(Note: Full-context `F4`/`F6` speculated overlap caused `Turret`/`Dish elevation` failures, whereas SolidCraft's drive reply reported `unconnected` / `moved=false` — flagged transparently in our results.)*

---

## Run It Yourself

### Prerequisites
- Python 3.9+ (stdlib only for API client & dashboard server; `pypdf` for PDF indexing)
- [`uv`](https://docs.astral.sh/uv/) + `uvx solidcraft` (`solidcraft-cli 0.67.1`, runs cleanly on an 8 GB Apple Silicon Mac — ~15 s eval, peak RSS 1.89 GiB, 0 swaps)
- SubQ API key (`export SUBQ_API_KEY=...`)

### 1. Fetch official spec PDFs
NASA PDFs (`public_domain`) are committed directly in `specs/`. Manufacturer-copyrighted datasheets (Raspberry Pi 5, Pololu 25D, Samsung INR18650-25R) are `.gitignore`d and downloaded reproducibly with SHA-256 verification:

```bash
python3 scripts/fetch_specs.py
```

### 2. Verify SELENE baseline CAD & motion
```bash
python3 src/verify_cad.py --design data/Rover-v7.solidcraft --out runs/baseline_motion_report.json
```

### 3. Run blind RAG vs. Full-Context ablation + Round 2 self-repair
```bash
python3 src/run_audit.py --modes rag_baseline --effort high --eval-json data/eval_out.json
python3 src/run_audit.py --modes full_context --effort high --apply-patch --eval-json data/eval_out.json
python3 src/run_repair_round.py
```

### 4. Launch the interactive dashboard UI
```bash
python3 src/serve.py
# open http://127.0.0.1:8787
```

Or build the sanitized static site (Vercel Hobby / GitHub Pages):
```bash
python3 scripts/build_static.py
```

---

## Repo Layout
```text
motionproof/
├── data/Rover-v7.solidcraft      # Untouched SELENE fixture (MIT/Apache-2.0)
├── specs/                        # Public-domain NASA PDFs + manifest.json (SHA-256)
├── src/
│   ├── verify_cad.py             # Fixed SolidCraft MCP verifier (per-pair, moved/conflict checks)
│   ├── verify_citations.py       # Deterministic verbatim quote & page verifier
│   ├── subq_client.py            # Zero-dep SubQ Files + streaming Responses API client
│   ├── run_audit.py              # Blind RAG baseline vs. Full-Context Savant runner
│   ├── run_repair_round.py       # Round 2 verifier-feedback self-repair + re-verify
│   └── serve.py                  # Lightweight stdlib local dashboard server
├── ui/                           # Zero-build interactive dashboard (HTML/CSS/JS)
├── scripts/
│   ├── fetch_specs.py            # Reproducible PDF fetcher + SHA-256 verification
│   ├── build_static.py           # Sanitized dist/ builder for Vercel / GitHub Pages
│   └── make_demo_video.py        # 0°→120° side-by-side MP4/GIF renderer
├── assets/views/                 # Rendered CAD views & side-by-side proof cards
└── runs/                         # Recorded baseline, patched, RAG, & Full-Context results
```

## Credits & Licenses
- **MotionProof code:** MIT License ([LICENSE](LICENSE))
- **SELENE Rover CAD model:** [`selun3/solidcraft-rover`](https://github.com/selun3/solidcraft-rover) (MIT OR Apache-2.0)
- **CAD engine:** [SolidCraft](https://github.com/tangency-labs/solidcraft) (`solidcraft-cli 0.67.1`, MIT OR Apache-2.0)
- **Standards:** NASA Technical Reports Server (`ntrs.nasa.gov`, U.S. government public domain). Manufacturer datasheets fetched via `scripts/fetch_specs.py` remain copyright of their respective owners.

Built for **Subquadratic's Contextmaxxing Competition** — `#BuiltWithSavant` `#contest`.
