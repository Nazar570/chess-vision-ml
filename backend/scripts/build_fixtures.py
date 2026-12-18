from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import fitz

from app.services.book_layout_service import Paragraph, extract_page_elements
from app.services.pdf_service import detect_vision_diagrams
from app.services.pipeline_service import process_pdf_to_study

OUT = Path(__file__).resolve().parents[1] / "tests" / "fixtures"


def bold_runs(mask):
    runs, start = [], None
    for i, flag in enumerate(list(mask) + [False]):
        if flag and start is None:
            start = i
        elif not flag and start is not None:
            runs.append([start, i])
            start = None
    return runs


def dump_elements(pdf: Path, pages=None) -> dict:
    doc = fitz.open(pdf)
    items, sizes = [], {}
    for page_no, page in enumerate(doc, 1):
        if pages and page_no not in pages:
            continue
        elements, plain, size = extract_page_elements(page, page_no, diagram_detector=detect_vision_diagrams)
        sizes[size] = sizes.get(size, 0) + len(plain)
        for el in elements:
            if isinstance(el, Paragraph):
                items.append({
                    "kind": "para", "page": el.page, "text": el.text, "bold": bold_runs(el.bold),
                    "size": el.size, "n_lines": el.n_lines, "centered": el.centered,
                })
            else:
                items.append({
                    "kind": "diagram", "page": el.page, "placement": el.placement, "index": el.index,
                    "source": el.source, "confidence": round(el.confidence, 4), "turn": el.turn,
                })
    return {
        "source": pdf.name,
        "pages": sorted(pages) if pages else None,
        "body_size": max(sizes, key=sizes.get),
        "elements": items,
    }


def write(name: str, data: dict) -> None:
    (OUT / name).write_text(json.dumps(data, ensure_ascii=False, indent=0))
    print(f"wrote {OUT / name}")


def main() -> None:
    pdf_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.home() / "Documents"
    OUT.mkdir(parents=True, exist_ok=True)

    game = pdf_dir / "chess_test_pdf-8-10.pdf"
    write("qc_game_pages_8_10_elements.json", dump_elements(game))
    study = process_pdf_to_study(str(game))
    study["summary"]["elapsed_s"] = 0.0
    write("qc_game_pages_8_10_study.json", study)

    write("workbook_pages_elements.json", dump_elements(pdf_dir / "chess_25_pages.pdf", {12, 13, 18, 19, 20}))


if __name__ == "__main__":
    main()
