# MotionProof demo

This repository serves a recorded audit of the SELENE rover. Explore wheel interference, inspect individual joint tests, and compare available SubQ Savant findings against their source documents. The dashboard labels reference measurements and pending runs. It makes no inference calls. PDF links point to the sources in the specification manifest.

## Vercel

Import this repository from the GitHub account connected to your personal Hobby team. Use **Other** as the framework, keep the repository root, and leave the build command empty. The output directory is `public` as set in [vercel.json](vercel.json). No environment variables or dependency installation are needed. Treat everything under `public/` as publicly accessible.

For a local preview run `python3 -m http.server 8787 --bind 127.0.0.1 --directory public` and open http://127.0.0.1:8787/.

## Refresh a recorded audit

Run `python3 refresh.py ../motionproof` locally after the audit produces a new dashboard report. This updates the selected data fields, manifest and eight images. Review the changes under `public/` before committing and pushing to `main`. The deployment uses the committed snapshot and requires no connection to the CAD workstation.

This deployment repository is separate from the source project used to generate the audit.
