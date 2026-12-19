"""Rebuild the local page index for retrieval and citation checks."""
import json
from pathlib import Path

from pypdf import PdfReader

SPECS = Path(__file__).resolve().parents[1] / "specs"


def main():
    documents = json.loads((SPECS / "manifest.json").read_text(encoding="utf-8"))["documents"]
    pages = []
    for doc in documents:
        reader = PdfReader(SPECS / doc["filename"])
        if len(reader.pages) != doc["pages"]:
            raise ValueError(f"Unexpected page count for {doc['filename']}")
        for n, page in enumerate(reader.pages, 1):
            pages.append({"doc": doc["filename"], "title": doc["title"],
                          "page": n, "text": page.extract_text() or ""})
    (SPECS / "_text_index.json").write_text(json.dumps({"pages": pages}), encoding="utf-8")
    print(f"Indexed {len(pages)} pages from {len(documents)} documents.")


if __name__ == "__main__":
    main()
