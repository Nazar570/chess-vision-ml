from __future__ import annotations

import json
import os
from pathlib import Path
from typing import List

import pytest

from app.services.book_layout_service import DiagramElement, Paragraph

FIXTURES = Path(__file__).parent / "fixtures"
PDF_DIR = Path(os.getenv("CHESS_TEST_PDF_DIR", str(Path.home() / "Documents")))

QC_3_PAGES = PDF_DIR / "chess_test_pdf-8-10.pdf"
QC_FULL = PDF_DIR / "chess_test_pdf.pdf"
WORKBOOK = PDF_DIR / "chess_25_pages.pdf"

SHORT_LJUBOJEVIC = (
    "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 a6 Be3 e6 f3 Be7 Qd2 b5 g4 Bb7 O-O-O O-O "
    "h4 Nc6 Nxc6 Bxc6 g5 Nd7 Ne2 d5 Nd4 Bb7 Bh3 Ne5 Qe1 Nc4 f4 Nxe3 Qxe3 Qa5 Kb1 dxe4 "
    "Nxe6 Rfe8 h5 Bd8 Rd7 Bc6 Qd4 Bf6 gxf6 Bxd7 Qxd7 Qb6 Nxg7 Red8 Qg4 Kh8 Ne8"
).split()


def load_elements(name: str):
    data = json.loads((FIXTURES / name).read_text())
    elements: List[object] = []
    for item in data["elements"]:
        if item["kind"] == "para":
            bold = [False] * len(item["text"])
            for start, end in item["bold"]:
                bold[start:end] = [True] * (end - start)
            elements.append(
                Paragraph(
                    page=item["page"], text=item["text"], bold=bold, size=item["size"],
                    n_lines=item["n_lines"], centered=item["centered"],
                )
            )
        else:
            elements.append(
                DiagramElement(
                    page=item["page"], placement=item["placement"], index=item["index"],
                    source=item["source"], confidence=item["confidence"], turn=item.get("turn"),
                )
            )
    return elements, data["body_size"]


def para(text: str, bold: str = "", page: int = 1, size: float = 10.0, **kwargs) -> Paragraph:
    mask = [False] * len(text)
    if bold == "*":
        mask = [True] * len(text)
    elif bold:
        start = text.index(bold)
        mask[start : start + len(bold)] = [True] * len(bold)
    return Paragraph(page=page, text=text, bold=mask, size=size, **kwargs)


def diagram(placement: str, page: int = 1, index: int = 1, turn=None) -> DiagramElement:
    return DiagramElement(page=page, placement=placement, index=index, turn=turn)


def main_sans(game) -> List[str]:
    return [n.san for n in game.main_line]


def find_node(game, label: str):
    for node in game.nodes:
        if node.label == label:
            return node
    raise AssertionError(f"no node {label}; have {[n.label for n in game.nodes][:60]}")


def line_sans(node) -> List[str]:
    out = [node.san]
    while node.children:
        node = node.children[0]
        out.append(node.san)
    return out


needs_qc_3_pages = pytest.mark.skipif(not QC_3_PAGES.exists(), reason=f"{QC_3_PAGES} not available")
needs_qc_full = pytest.mark.skipif(not QC_FULL.exists(), reason=f"{QC_FULL} not available")
needs_workbook = pytest.mark.skipif(not WORKBOOK.exists(), reason=f"{WORKBOOK} not available")
