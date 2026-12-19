#!/usr/bin/env python3
"""Deterministic verbatim citation verifier against specs/_text_index.json."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


def _norm(s: str) -> str:
    s = s.lower()
    s = re.sub(r"[\u2010-\u2015\u2212]", "-", s)
    s = re.sub(r"[\u2018\u2019]", "'", s)
    s = re.sub(r"[\u201c\u201d]", '"', s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def load_index(index_path: Path) -> dict[tuple[str, int], str]:
    data = json.loads(index_path.read_text(encoding="utf-8"))
    out: dict[tuple[str, int], str] = {}
    for p in data["pages"]:
        out[(p["doc"], int(p["page"]))] = _norm(p["text"])
    return out


def verify_citations(citations: list[dict[str, Any]], index: dict[tuple[str, int], str]) -> dict[str, Any]:
    checked = []
    verified = 0
    unverified_ocr_or_missing = 0
    wrong_page = 0

    by_doc: dict[str, list[tuple[int, str]]] = {}
    for (doc, pg), txt in index.items():
        by_doc.setdefault(doc, []).append((pg, txt))

    for cit in citations:
        doc = str(cit.get("doc", "")).strip()
        try:
            page = int(cit.get("page", 0))
        except (TypeError, ValueError):
            page = 0
        quote = str(cit.get("quote", "")).strip()
        nq = _norm(quote)
        if not doc or not nq or len(nq) < 8:
            checked.append({**cit, "status": "too_short_or_incomplete"})
            unverified_ocr_or_missing += 1
            continue

        page_txt = index.get((doc, page), "")
        if page_txt and nq in page_txt:
            verified += 1
            checked.append({**cit, "status": "verified_exact_page"})
            continue

        # Also check partial 80% token match if PDF ligature/line-break dropped a char
        if page_txt:
            words = [w for w in re.split(r"\W+", nq) if len(w) >= 3]
            if words:
                hit = sum(1 for w in words if w in page_txt) / len(words)
                if hit >= 0.90:
                    verified += 1
                    checked.append({**cit, "status": "verified_high_overlap", "overlap": round(hit, 3)})
                    continue

        # Check if quote lives on a different page in the same doc
        alt_page = next((pg for pg, txt in by_doc.get(doc, []) if nq in txt), None)
        if alt_page is not None:
            wrong_page += 1
            checked.append({**cit, "status": "found_different_page", "actual_page": alt_page})
            continue

        # Likely scanned/drawing page (visual PDF) or hallucination — flag honestly!
        page_len = len(page_txt)
        status = "unverified_visual_page" if page_len < 120 else "unverified_not_found"
        unverified_ocr_or_missing += 1
        checked.append({**cit, "status": status, "page_text_chars": page_len})

    return {
        "total": len(citations),
        "verified": verified,
        "wrong_page": wrong_page,
        "unverified": unverified_ocr_or_missing,
        "details": checked,
    }
