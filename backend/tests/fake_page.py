from __future__ import annotations

from typing import List, Optional

from app.services.diagram_font_service import MARROQUIN, NIC

CELL = 20.0


def encode_rows(placement: str, layout) -> List[str]:
    glyph_for = {fen: glyph for glyph, fen in layout.pieces.items()}
    rows = []
    for rank_index, rank in enumerate(placement.split("/")):
        row, file_index = "", 0
        for ch in rank:
            for piece in ([None] * int(ch) if ch.isdigit() else [ch]):
                dark = (rank_index + file_index) % 2 == 1
                if piece is None:
                    row += layout.empty_dark[0] if dark else layout.empty_light[0]
                else:
                    glyph = glyph_for[piece]
                    row += glyph.upper() if dark == layout.upper_on_dark else glyph
                file_index += 1
        rows.append(row)
    return rows


class FakePage:
    def __init__(self):
        self._spans = []

    def add_board(self, placement: str, layout=MARROQUIN, x: float = 100.0, y: float = 100.0,
                  rows: Optional[List[str]] = None) -> "FakePage":
        font = "Chess-Merida-Regular" if layout is MARROQUIN else "NICRoest"
        for r, row in enumerate(rows or encode_rows(placement, layout)):
            self.add_text(row, font, x, y + r * CELL, size=CELL, advance=CELL)
        return self

    def add_text(self, text: str, font: str, x: float, y: float, size: float = 10.0,
                 advance: Optional[float] = None) -> "FakePage":
        advance = advance or size * 0.5
        chars = [
            {"c": ch, "origin": (x + i * advance, y + size), "bbox": (x + i * advance, y, x + (i + 1) * advance, y + size)}
            for i, ch in enumerate(text)
        ]
        self._spans.append({
            "font": font, "size": size, "flags": 0, "text": text, "chars": chars,
            "bbox": (x, y, x + len(text) * advance, y + size), "origin": (x, y + size),
        })
        return self

    def get_text(self, kind: str = "dict", **_):
        lines = []
        for span in self._spans:
            item = dict(span)
            if kind == "dict":
                item.pop("chars")
            else:
                item.pop("text")
            lines.append({"spans": [item], "bbox": span["bbox"], "dir": (1.0, 0.0), "wmode": 0})
        return {"width": 600.0, "height": 800.0, "blocks": [{"type": 0, "bbox": (0, 0, 600, 800), "lines": lines}]}
