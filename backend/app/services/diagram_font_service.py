from __future__ import annotations

import re
from functools import lru_cache
from collections import Counter
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple


@dataclass(frozen=True, eq=False)
class _Layout:
    name: str
    pieces: Dict[str, str]
    empty_light: str
    empty_dark: str
    upper_on_dark: bool
    blank_is_square: bool

    def piece_for(self, plain: str) -> Optional[str]:
        return self.pieces.get(plain.lower()) if plain.isalpha() else None

    def is_square(self, plain: str) -> bool:
        return plain in self.empty_light or plain in self.empty_dark or plain.lower() in self.pieces


MARROQUIN = _Layout(
    name="marroquin",
    pieces={
        "p": "P", "n": "N", "b": "B", "r": "R", "q": "Q", "k": "K",
        "o": "p", "m": "n", "v": "b", "t": "r", "w": "q", "l": "k",
    },
    empty_light=" *",
    empty_dark="+",
    upper_on_dark=True,
    blank_is_square=True,
)

NIC = _Layout(
    name="nic",
    pieces={
        "i": "P", "n": "N", "b": "B", "r": "R", "q": "Q", "k": "K",
        "j": "p", "s": "n", "l": "b", "t": "r", "d": "q", "m": "k",
    },
    empty_light=".",
    empty_dark="_",
    upper_on_dark=False,
    blank_is_square=False,
)

_FONT_LAYOUTS = (
    (re.compile(r"roest", re.IGNORECASE), NIC),
    (
        re.compile(
            r"merida|leipzig|chess[\s_-]?(alpha|cases|condal|kingdom|lucena|magnetic|mark|maya|"
            r"mediaeval|motif|usual|adventurer|berlin|alfonso|diagram)|diagram",
            re.IGNORECASE,
        ),
        MARROQUIN,
    ),
)

_NIC_ROW_RE = re.compile(r"^\s*[._ijnsblrtqdkmIJNSBLRTQDKM]{8}\s*$")


def _nic_row_ok(text: str) -> bool:
    row = text.strip()
    if len(row) != 8 or not _NIC_ROW_RE.match(row):
        return False
    lights = [ch == "." or ch.isupper() for ch in row]
    return all(a != b for a, b in zip(lights, lights[1:])) and ("." in row or "_" in row)


@lru_cache(maxsize=256)
def font_layout(font_name: str) -> Optional[_Layout]:
    if not font_name or re.search(r"fig", font_name, re.IGNORECASE):
        return None
    for pattern, layout in _FONT_LAYOUTS:
        if pattern.search(font_name):
            return layout
    return None


def is_diagram_font(font_name: str) -> bool:
    return font_layout(font_name) is not None


def page_diagram_fonts(page_dict: dict) -> Dict[str, _Layout]:
    fonts: Dict[str, _Layout] = {}
    row_like: Counter = Counter()
    for block in page_dict.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                font = span.get("font", "")
                if font in fonts:
                    continue
                layout = font_layout(font)
                if layout is not None:
                    fonts[font] = layout
                elif _nic_row_ok(span.get("text", "")):
                    row_like[font] += 1
    for font, count in row_like.items():
        if count >= 8 and not re.search(r"fig", font, re.IGNORECASE):
            fonts[font] = NIC
    return fonts


def _plain(ch: str) -> str:
    code = ord(ch)
    if 0xF000 <= code <= 0xF0FF:
        return chr(code - 0xF000)
    return ch


@dataclass
class FontDiagram:
    bbox: Tuple[float, float, float, float]
    placement: str
    turn: Optional[str] = None


@dataclass
class _Glyph:
    x: float
    y: float
    ch: str
    size: float
    width_zero: bool = False
    layout: _Layout = MARROQUIN


def _cluster_values(values: List[float], tol: float) -> List[float]:
    centres: List[List[float]] = []
    for v in sorted(values):
        if centres and abs(v - centres[-1][-1]) <= tol:
            centres[-1].append(v)
        else:
            centres.append([v])
    return [sum(c) / len(c) for c in centres]


def _split_boards(glyphs: List[_Glyph]) -> List[List[_Glyph]]:
    if not glyphs:
        return []
    rows: Dict[float, List[_Glyph]] = {}
    for g in glyphs:
        key = round(g.y * 2) / 2
        rows.setdefault(key, []).append(g)

    def split_run(run: List[_Glyph]) -> List[List[_Glyph]]:
        size = max(run[0].size, 1.0)
        if len(run) < 2 or (run[-1].x - run[0].x) / size + 1 <= 11:
            return [run]
        cut = max(range(1, len(run)), key=lambda i: run[i].x - run[i - 1].x)
        return split_run(run[:cut]) + split_run(run[cut:])

    ordered: List[Tuple[float, List[_Glyph]]] = []
    for y, row in sorted(rows.items()):
        row.sort(key=lambda g: g.x)
        runs = [[row[0]]]
        for g in row[1:]:
            if g.x - runs[-1][-1].x > 3.0 * max(g.size, 1.0):
                runs.append([g])
            else:
                runs[-1].append(g)
        for run in runs:
            for part in split_run(run):
                ordered.append((y, part))

    boards: List[List[Tuple[float, List[_Glyph]]]] = []
    for y, row in ordered:
        size = row[0].size
        x0 = min(g.x for g in row)
        x1 = max(g.x for g in row)
        placed = False
        for board in boards:
            last_y, last_row = board[-1]
            bx0 = min(g.x for _, r in board for g in r)
            bx1 = max(g.x for _, r in board for g in r)
            same_scale = abs(last_row[0].size - size) < 0.5
            adjacent = 0 < (y - last_y) <= size * 1.35
            overlap = x0 <= bx1 + size and x1 >= bx0 - size
            if same_scale and adjacent and overlap:
                board.append((y, row))
                placed = True
                break
        if not placed:
            boards.append([(y, row)])
    return [[g for _, row in board for g in row] for board in boards if len(board) >= 8]


def _decode_board(glyphs: List[_Glyph], *, include_empty=False) -> Optional[FontDiagram]:
    layout = Counter(g.layout for g in glyphs).most_common(1)[0][0]

    def _is_square_glyph(ch: str) -> bool:
        return layout.is_square(_plain(ch))

    size = Counter(round(g.size, 1) for g in glyphs).most_common(1)[0][0]
    if size <= 0:
        return None
    tol = size * 0.3

    ys = _cluster_values([g.y for g in glyphs], tol)
    xs = _cluster_values([g.x for g in glyphs], tol)
    if len(ys) < 8 or len(xs) < 2:
        return None

    gaps = [round(b - a, 1) for a, b in zip(xs, xs[1:]) if b - a > size * 0.5]
    step = Counter(gaps).most_common(1)[0][0] if gaps else size
    if not (size * 0.6 <= step <= size * 1.6):
        step = size

    def nearest(values: List[float], v: float) -> int:
        return min(range(len(values)), key=lambda i: abs(values[i] - v))

    row_glyphs: Dict[int, List[_Glyph]] = {}
    for g in glyphs:
        row_glyphs.setdefault(nearest(ys, g.y), []).append(g)

    def is_square_row(idx: int) -> bool:
        row = row_glyphs.get(idx, [])
        squares = sum(1 for g in row if _is_square_glyph(g.ch) and _plain(g.ch) != " ")
        return squares >= 1 and squares * 2 >= sum(1 for g in row if _plain(g.ch) != " ")

    start_row = None
    for first in range(0, len(ys) - 7):
        window = range(first, first + 8)
        if all(is_square_row(i) or not row_glyphs.get(i) for i in window) and any(
            is_square_row(i) for i in window
        ):
            if first > 0 and is_square_row(first - 1) and first + 8 < len(ys):
                continue
            start_row = first
            break
    if start_row is None:
        return None

    board_glyphs = [g for i in range(start_row, start_row + 8) for g in row_glyphs.get(i, [])]
    if not board_glyphs:
        return None

    col_votes: Counter = Counter()
    x_min = min(g.x for g in board_glyphs)
    for g in board_glyphs:
        col = round((g.x - x_min) / step)
        if _is_square_glyph(g.ch) and _plain(g.ch) != " ":
            col_votes[col] += 1
    if not col_votes:
        return None
    occupied = sorted(col_votes)
    best_first, best_score = occupied[0], -1
    for first in range(occupied[0], occupied[-1] + 1):
        score = sum(col_votes[c] for c in range(first, first + 8))
        if score >= best_score:
            best_first, best_score = first, score
        if first + 7 >= occupied[-1]:
            break
    first_col = best_first

    grid: List[List[Optional[str]]] = [[None] * 8 for _ in range(8)]
    for r in range(8):
        for g in row_glyphs.get(start_row + r, []):
            col = round((g.x - x_min) / step) - first_col
            if not (0 <= col < 8):
                continue
            plain = _plain(g.ch)
            piece = layout.piece_for(plain)
            dark_square = (r + col) % 2 == 1
            if piece and (plain.isupper() == layout.upper_on_dark) != dark_square:
                return None
            if plain != " " and plain in layout.empty_dark and not dark_square:
                return None
            if plain != " " and plain in layout.empty_light and dark_square:
                return None
            if piece:
                if g.width_zero:
                    return None
                grid[r][col] = piece

    rows_fen = []
    for row in grid:
        out, empty = "", 0
        for cell in row:
            if cell is None:
                empty += 1
            else:
                if empty:
                    out += str(empty)
                    empty = 0
                out += cell
        if empty:
            out += str(empty)
        rows_fen.append(out)
    placement = "/".join(rows_fen)

    empty_grid = (include_empty and placement == "8/8/8/8/8/8/8/8"
                  and all(sum(layout.is_square(_plain(g.ch)) for g in row_glyphs[row]) >= 8
                          for row in range(start_row, start_row + 8)))
    if not empty_grid and (placement.count("K") != 1 or placement.count("k") != 1):
        return None

    x_left = x_min + first_col * step
    y_top = ys[start_row] - step
    bbox = (x_left, y_top, x_left + 8 * step, y_top + 8 * step)
    return FontDiagram(bbox=bbox, placement=placement)


_WHITE_TO_MOVE = {0x86, 0x6F, 0x70, 0x71, 0x72, 0xA8, 0x25A1, 0x25FB, 0x25CB, 0x2B1C}
_BLACK_TO_MOVE = {0x84, 0x6E, 0xA7, 0x25A0, 0x25FC, 0x25CF, 0x2B1B}
_SYMBOL_FONT_RE = re.compile(r"wingdings|dingbats|symbol", re.IGNORECASE)


def _side_markers(page_dict: dict) -> List[Tuple[float, float, str]]:
    markers = []
    for block in page_dict.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                text = span.get("text", "").strip()
                if len(text) != 1:
                    continue
                code = ord(text)
                if 0xF000 <= code <= 0xF0FF:
                    code -= 0xF000
                symbol_font = bool(_SYMBOL_FONT_RE.search(span.get("font", "")))
                if code < 0x2000 and not symbol_font:
                    continue
                turn = "w" if code in _WHITE_TO_MOVE else "b" if code in _BLACK_TO_MOVE else None
                if turn:
                    x0, y0, x1, y1 = span["bbox"]
                    markers.append(((x0 + x1) / 2, (y0 + y1) / 2, turn))
    return markers


def decode_font_diagrams(page, page_dict=None, *, include_empty=False) -> List[FontDiagram]:
    if page_dict is None:
        page_dict = page.get_text("dict")
    fonts = page_diagram_fonts(page_dict)
    if not fonts:
        return []
    raw = page.get_text("rawdict")
    glyphs: List[_Glyph] = []
    for block in raw.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                layout = fonts.get(span.get("font", ""))
                if layout is None:
                    continue
                size = float(span.get("size", 0) or 0)
                chars = list(span.get("chars", []))
                while chars and _plain(chars[-1]["c"]) == " ":
                    chars.pop()
                if not layout.blank_is_square:
                    chars = [c for c in chars if _plain(c["c"]) != " "]
                for ch in chars:
                    ox, oy = ch["origin"]
                    bx0, _, bx1, _ = ch.get("bbox", (0.0, 0.0, 1.0, 0.0))
                    glyphs.append(
                        _Glyph(
                            x=float(ox),
                            y=float(oy),
                            ch=ch["c"],
                            size=size,
                            width_zero=abs(bx1 - bx0) < 0.01,
                            layout=layout,
                        )
                    )

    diagrams: List[FontDiagram] = []
    for board in _split_boards(glyphs):
        decoded = _decode_board(board, include_empty=include_empty)
        if decoded is not None:
            diagrams.append(decoded)
    diagrams.sort(key=lambda d: (d.bbox[1], d.bbox[0]))

    if diagrams:
        for mx, my, turn in _side_markers(page_dict):
            for d in diagrams:
                x0, y0, x1, y1 = d.bbox
                cell = (x1 - x0) / 8
                beside = (x0 - 2.5 * cell <= mx <= x0) or (x1 <= mx <= x1 + 2.5 * cell)
                if beside and y0 - cell <= my <= y1 + cell:
                    d.turn = d.turn or turn
                    break
    return diagrams
