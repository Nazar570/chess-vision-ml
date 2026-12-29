from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Sequence, Tuple, Union

from app.services.book_contents_service import is_contents_heading
from app.services.diagram_font_service import decode_font_diagrams, page_diagram_fonts
from app.utils.geometry import overlap_ratio
from app.services.notation_service import is_figurine_font, normalize_glyphs

BBox = Tuple[float, float, float, float]

_BOLD_FONT_RE = re.compile(r"bold|black|heavy|semibold|demi", re.IGNORECASE)
_SYMBOL_FONT_RE = re.compile(r"wingdings|webdings|dingbats", re.IGNORECASE)

MIN_TEXT_CHARS = 25


@dataclass
class Paragraph:
    page: int
    text: str
    bold: List[bool]
    size: float = 0.0
    bbox: BBox = (0.0, 0.0, 0.0, 0.0)
    n_lines: int = 1
    centered: bool = False
    heading_hint: bool = False
    kind: str = "para"
    breaks: List[int] = field(default_factory=list)

    @property
    def all_bold(self) -> bool:
        letters = [b for ch, b in zip(self.text, self.bold) if not ch.isspace()]
        return bool(letters) and all(letters)

    @property
    def any_bold(self) -> bool:
        return any(self.bold)


@dataclass
class DiagramElement:
    page: int
    placement: str
    bbox: BBox = (0.0, 0.0, 0.0, 0.0)
    source: str = "font"
    confidence: float = 1.0
    index: int = 1
    turn: Optional[str] = None
    playable: bool = True
    kind: str = "diagram"


Element = Union[Paragraph, DiagramElement]


@dataclass
class _Line:
    x0: float
    y0: float
    x1: float
    y1: float
    chars: List[str]
    bold: List[bool]
    size: float
    soft_break: bool = False
    paragraph_end: bool = False
    diagram: Optional[DiagramElement] = None
    region: int = 0

    @property
    def text(self) -> str:
        return "".join(self.chars)

    @property
    def all_bold(self) -> bool:
        letters = [b for ch, b in zip(self.chars, self.bold) if not ch.isspace()]
        return bool(letters) and all(letters)


def _span_is_bold(span: dict) -> bool:
    return bool(int(span.get("flags", 0)) & 16) or bool(_BOLD_FONT_RE.search(span.get("font", "")))


def _clean_span_text(text: str, font: str) -> str:
    figurine = is_figurine_font(font)
    cleaned = normalize_glyphs(text, figurine_font=figurine)
    return "".join(
        ch for ch in cleaned
        if not (0xE000 <= ord(ch) <= 0xF8FF) and (ch == " " or ord(ch) >= 0x20) and not (0x7F <= ord(ch) <= 0x9F)
    )


def _page_lines(page_dict: dict) -> List[_Line]:
    diagram_fonts = page_diagram_fonts(page_dict)
    lines: List[_Line] = []
    for block in page_dict.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            chars: List[str] = []
            bold: List[bool] = []
            sizes: Counter = Counter()
            x0 = y0 = float("inf")
            x1 = y1 = float("-inf")
            soft_break = False
            for span in line.get("spans", []):
                font = span.get("font", "")
                if font in diagram_fonts or _SYMBOL_FONT_RE.search(font):
                    continue
                raw = span.get("text", "")
                if not raw:
                    continue
                soft_break = raw.rstrip().endswith("\u00ad")
                text = _clean_span_text(raw, font)
                if not text:
                    continue
                is_bold = _span_is_bold(span)
                chars.extend(text)
                bold.extend([is_bold] * len(text))
                size = float(span.get("size", 0) or 0)
                sizes[round(size, 1)] += len(text.strip())
                sx0, sy0, sx1, sy1 = span["bbox"]
                trailing = len(text) - len(text.rstrip())
                sx1 -= trailing * size * 0.25
                if text.strip():
                    x0, y0 = min(x0, sx0), min(y0, sy0)
                    x1, y1 = max(x1, sx1), max(y1, sy1)
            if not "".join(chars).strip() or x0 == float("inf"):
                continue
            size = sizes.most_common(1)[0][0] if sizes else 0.0
            lines.append(
                _Line(x0=x0, y0=y0, x1=x1, y1=y1, chars=chars, bold=bold, size=size, soft_break=soft_break)
            )
    return lines


def _strip_page_furniture(lines: List[_Line], height: float) -> List[_Line]:
    numbers = [
        line for line in lines if re.fullmatch(r"\d{1,4}", line.text.strip())
        and (line.y1 < height * .12 or line.y0 > height * .88)
    ]
    top = [line.y0 for line in numbers if line.y1 < height * .085]
    return [
        line for line in lines if line not in numbers
        and not (len(line.text.strip()) <= 90 and any(abs(line.y0 - y) < 2 for y in top))
    ]


def _attach_contents_folios(lines: List[_Line]) -> List[_Line]:
    ordered = sorted(lines, key=lambda line: (line.y0, line.x0))
    if not any(is_contents_heading(line.text) for line in ordered[:6]):
        return lines
    left = min(line.x0 for line in ordered)
    right = max(line.x1 for line in ordered)
    folios = [
        line for line in ordered if re.fullmatch(r"\d{1,4}", line.text.strip())
        and line.x0 > left + .75 * (right - left) and right - line.x1 <= line.size * 2
    ]
    if len(folios) < 3:
        return lines

    labels = [line for line in ordered if line not in folios]
    attached = set()
    for folio in folios:
        candidates = [
            line for line in labels if line.x1 < folio.x0 and abs(line.y0 - folio.y0) <= .7 * folio.size
        ]
        if not candidates:
            continue
        same_row = next((line for line in candidates if abs(line.y0 - folio.y0) <= 2.5), None)
        label = same_row if same_row is not None else candidates[-1]
        label.chars.extend([" ", *folio.chars])
        label.bold.extend([False, *folio.bold])
        label.paragraph_end = True
        attached.add(id(folio))
    return [line for line in lines if id(line) not in attached]


_GUTTER = 4.0


def _row_sorted(boxes: List[_Line]) -> List[_Line]:
    ordered = sorted(boxes, key=lambda b: (b.y0, b.x0))
    rows: List[List[_Line]] = []
    for b in ordered:
        if rows and b.diagram is None and rows[-1][0].diagram is None and abs(b.y0 - rows[-1][0].y0) <= 2.5:
            rows[-1].append(b)
        else:
            rows.append([b])
    out: List[_Line] = []
    for row in rows:
        out.extend(sorted(row, key=lambda b: b.x0))
    return out


def _column_bands(boxes: List[_Line], x: float):
    runs: List[Tuple[str, List[_Line]]] = []
    current: List[_Line] = []
    for b in sorted(boxes, key=lambda b: (b.y0, b.x0)):
        crossing = b.x0 < x + _GUTTER / 2 and b.x1 > x - _GUTTER / 2
        if crossing:
            if current:
                runs.append(("cols", current))
                current = []
            runs.append(("wide", [b]))
        else:
            current.append(b)
    if current:
        runs.append(("cols", current))
    return runs


def _row_count(boxes: List[_Line]) -> int:
    rows = 0
    last_y = None
    for b in sorted(boxes, key=lambda b: b.y0):
        if b.diagram is not None:
            rows += 3
            last_y = None
        elif last_y is None or b.y0 - last_y > 2.5:
            rows += 1
            last_y = b.y0
    return rows


def _band_is_two_column(band: List[_Line], x: float) -> bool:
    left = [b for b in band if b.x1 <= x]
    right = [b for b in band if b.x0 >= x]
    if _row_count(left) < 3 or _row_count(right) < 3:
        return False
    l0, l1 = min(b.y0 for b in left), max(b.y1 for b in left)
    r0, r1 = min(b.y0 for b in right), max(b.y1 for b in right)
    overlap = min(l1, r1) - max(l0, r0)
    return overlap > 0.3 * min(l1 - l0, r1 - r0)


def _is_diagram_column(items: List[_Line]) -> bool:
    tops = [b.y0 for b in items if b.diagram is not None]
    if not tops:
        return False
    first = min(tops) - 3.0
    return all(b.diagram is not None or len(b.text.strip()) <= 12 or b.y1 <= first for b in items)


def _diagram_rows(diagram_side: List[_Line], text_side: List[_Line], counter: List[int], depth: int) -> List[_Line]:
    diagrams = sorted((b for b in diagram_side if b.diagram is not None), key=lambda b: b.y0)
    first_top = diagrams[0].y0 - 3.0
    out: List[_Line] = _order_boxes(
        [b for b in diagram_side + text_side if b.diagram is None and (b.y0 + b.y1) / 2 < first_top],
        counter, depth + 1,
    )
    for i, d in enumerate(diagrams):
        top = first_top if i == 0 else d.y0 - 3.0
        bottom = diagrams[i + 1].y0 - 3.0 if i + 1 < len(diagrams) else float("inf")

        def in_row(b: _Line) -> bool:
            return top <= (b.y0 + b.y1) / 2 < bottom

        labels = [b for b in diagram_side if b.diagram is None and in_row(b)]
        if labels:
            counter[0] += 1
            for b in labels:
                b.region = counter[0]
            out.extend(_row_sorted(labels))
        counter[0] += 1
        d.region = counter[0]
        out.append(d)
        out.extend(_order_boxes([b for b in text_side if in_row(b)], counter, depth + 1))
    return out


def _order_boxes(boxes: List[_Line], counter: List[int], depth: int = 0) -> List[_Line]:
    if not boxes:
        return []

    def leaf(items: List[_Line]) -> List[_Line]:
        counter[0] += 1
        for b in items:
            b.region = counter[0]
        return _row_sorted(items)

    x_min = min(b.x0 for b in boxes)
    x_max = max(b.x1 for b in boxes)
    width = x_max - x_min
    if len(boxes) < 4 or width < 150 or depth > 2:
        return leaf(boxes)

    best_x, best_score, best_wide = None, 0, 0
    x = x_min + 0.28 * width
    hi = x_max - 0.28 * width
    while x <= hi:
        score = wide = 0
        for kind, band in _column_bands(boxes, x):
            if kind == "wide":
                wide += 1
            elif _band_is_two_column(band, x):
                score += len(band)
        if score > best_score or (score == best_score and score and wide < best_wide):
            best_x, best_score, best_wide = x, score, wide
        x += 2.0
    if best_x is None or best_score < 4:
        return leaf(boxes)

    ordered: List[_Line] = []
    pending_wide: List[_Line] = []

    def flush_wide():
        nonlocal pending_wide
        if pending_wide:
            ordered.extend(leaf(pending_wide))
            pending_wide = []

    for kind, band in _column_bands(boxes, best_x):
        if kind == "wide" or not _band_is_two_column(band, best_x):
            pending_wide.extend(band)
            continue
        flush_wide()
        left = [b for b in band if b.x1 <= best_x]
        right = [b for b in band if b.x0 >= best_x]
        if _is_diagram_column(left) and not any(b.diagram is not None for b in right):
            ordered.extend(_diagram_rows(left, right, counter, depth))
        elif _is_diagram_column(right) and not any(b.diagram is not None for b in left):
            ordered.extend(_diagram_rows(right, left, counter, depth))
        else:
            ordered.extend(_order_boxes(left, counter, depth + 1))
            ordered.extend(_order_boxes(right, counter, depth + 1))
    flush_wide()
    return ordered


def _merge_fragments(lines: List[_Line]) -> List[_Line]:
    merged: List[_Line] = []
    for line in lines:
        prev = merged[-1] if merged else None
        if (
            prev is not None
            and prev.diagram is None
            and line.diagram is None
            and prev.region == line.region
            and abs(prev.y0 - line.y0) <= 2.5
            and line.x0 >= prev.x1 - 1.0
            and line.x0 - prev.x1 < 3.0 * max(prev.size, 6.0)
        ):
            if prev.chars and not prev.chars[-1].isspace():
                prev.chars.append(" ")
                prev.bold.append(prev.bold[-1])
            prev.chars.extend(line.chars)
            prev.bold.extend(line.bold)
            prev.x1 = max(prev.x1, line.x1)
            prev.y1 = max(prev.y1, line.y1)
            prev.soft_break = line.soft_break
        else:
            merged.append(line)
    return merged


class _ParagraphBuilder:
    def __init__(self, page: int):
        self.page = page
        self.chars: List[str] = []
        self.bold: List[bool] = []
        self.lines: List[_Line] = []
        self.breaks: List[int] = []

    def add(self, line: _Line) -> None:
        chars, bold = list(line.chars), list(line.bold)
        while chars and chars[0].isspace():
            chars.pop(0)
            bold.pop(0)
        if self.chars:
            prev_line = self.lines[-1]
            while self.chars and self.chars[-1].isspace():
                self.chars.pop()
                self.bold.pop()
            hyphenated = (
                len(self.chars) >= 2
                and self.chars[-1] == "-"
                and self.chars[-2].islower()
                and chars
                and chars[0].islower()
            )
            if prev_line.soft_break:
                pass
            elif hyphenated:
                self.breaks.append(len(self.chars) - 1)
            else:
                self.chars.append(" ")
                self.bold.append(self.bold[-1] if self.bold else False)
        for ch, b in zip(chars, bold):
            if ch.isspace():
                if self.chars and self.chars[-1] == " ":
                    continue
                ch = " "
            self.chars.append(ch)
            self.bold.append(b)
        self.lines.append(line)

    def build(self, column: Tuple[float, float]) -> Optional[Paragraph]:
        while self.chars and self.chars[-1].isspace():
            self.chars.pop()
            self.bold.pop()
        if not self.chars:
            return None
        x0 = min(l.x0 for l in self.lines)
        y0 = min(l.y0 for l in self.lines)
        x1 = max(l.x1 for l in self.lines)
        y1 = max(l.y1 for l in self.lines)
        sizes = Counter()
        for l in self.lines:
            sizes[l.size] += len(l.chars)
        col0, col1 = column
        col_width = max(col1 - col0, 1.0)
        centered = (
            len(self.lines) <= 2
            and abs((x0 + x1) / 2 - (col0 + col1) / 2) <= 0.04 * col_width
            and (x0 - col0) >= 0.08 * col_width
            and (col1 - x1) >= 0.08 * col_width
        )
        return Paragraph(
            page=self.page,
            text="".join(self.chars),
            bold=list(self.bold),
            size=sizes.most_common(1)[0][0],
            bbox=(x0, y0, x1, y1),
            n_lines=len(self.lines),
            centered=centered,
            breaks=list(self.breaks),
        )


def _build_page_elements(page_no: int, ordered: List[_Line]) -> List[Element]:
    elements: List[Element] = []
    region_bounds: Dict[int, Tuple[float, float]] = {}
    for line in ordered:
        lo, hi = region_bounds.get(line.region, (line.x0, line.x1))
        region_bounds[line.region] = (min(lo, line.x0), max(hi, line.x1))

    builder: Optional[_ParagraphBuilder] = None
    prev: Optional[_Line] = None

    def flush():
        nonlocal builder
        if builder is not None and prev is not None:
            para = builder.build(region_bounds[builder.lines[0].region])
            if para is not None:
                elements.append(para)
        builder = None

    for line in ordered:
        if line.diagram is not None:
            flush()
            elements.append(line.diagram)
            prev = line
            continue

        new_para = builder is None or prev is None or prev.diagram is not None
        if not new_para:
            size = max(line.size, 6.0)
            col_left = region_bounds[line.region][0]
            indent = line.x0 - prev.x0 > 0.45 * size and line.x0 > col_left + 0.45 * size
            new_para = (
                line.region != prev.region
                or line.y0 - prev.y1 > 0.75 * size
                or line.y0 < prev.y0 - 2.5
                or indent
                or prev.paragraph_end
                or line.all_bold != prev.all_bold
                or abs(line.size - prev.size) > 0.6
            )
        if new_para:
            flush()
            builder = _ParagraphBuilder(page_no)
        builder.add(line)
        prev = line
    flush()
    return elements


DiagramDetector = Callable[[object, Sequence[BBox]], List[Tuple[BBox, str, float]]]


_COORDINATE_LABEL_RE = re.compile(r"^(?:[1-8]|[a-hA-H](?:\s*[a-hA-H]){0,7}|\W)$")


def _only_grid_annotations(page, page_dict, box):
    if any(b["type"] == 1 and overlap_ratio(b["bbox"], box) for b in page_dict["blocks"]):
        return False
    fonts = page_diagram_fonts(page_dict)
    for block in page_dict["blocks"]:
        for line in block.get("lines", ()):
            for span in line["spans"]:
                if (span["font"] not in fonts and overlap_ratio(span["bbox"], box) > 0.5
                        and not re.fullmatch(r"[a-zA-Z]{2,}", span["text"].strip())):
                    return False
    cell = (box[2] - box[0]) / 8
    for path in page.get_drawings():
        rect = path["rect"]
        if not overlap_ratio(rect, box):
            continue
        items = path["items"]
        if path["type"] == "s" and len(items) == 1 and items[0][0] in ("l", "re"):
            continue
        if not (max(rect.width, rect.height) < cell / 2 and all(item[0] == "l" for item in items)):
            return False
    return True


def extract_page_elements(
    page,
    page_no: int,
    vision_diagrams: Optional[List[Tuple[BBox, str, float]]] = None,
    diagram_detector: Optional[DiagramDetector] = None,
    page_dict: Optional[dict] = None,
    raster_diagrams: Sequence[DiagramElement] = (),
) -> Tuple[List[Element], str, float]:
    if page_dict is None:
        page_dict = page.get_text("dict")
    page_height = float(page.rect.height)

    lines = _strip_page_furniture(_attach_contents_folios(_page_lines(page_dict)), page_height)

    diagrams: List[DiagramElement] = []
    decoded_boxes = []
    if page_diagram_fonts(page_dict):
        for d in decode_font_diagrams(page, page_dict, include_empty=True):
            if d.placement == "8/8/8/8/8/8/8/8":
                if _only_grid_annotations(page, page_dict, d.bbox):
                    decoded_boxes.append(d.bbox)
                continue
            decoded_boxes.append(d.bbox)
            diagrams.append(
                DiagramElement(
                    page=page_no, placement=d.placement, bbox=d.bbox, source="font", confidence=1.0, turn=d.turn
                )
            )
    vision = list(vision_diagrams or [])
    if diagram_detector is not None:
        vision += diagram_detector(page, [*decoded_boxes, *(d.bbox for d in raster_diagrams)])
    for diagram in raster_diagrams:
        if not any(overlap_ratio(diagram.bbox, box) > 0.3 for box in decoded_boxes):
            diagrams.append(diagram)
    for bbox, placement, confidence in vision:
        if any(overlap_ratio(bbox, d.bbox) > 0.3 for d in diagrams):
            continue
        diagrams.append(
            DiagramElement(page=page_no, placement=placement, bbox=bbox, source="cnn", confidence=confidence)
        )

    def inside_diagram(line: _Line) -> bool:
        box = (line.x0, line.y0, line.x1, line.y1)
        text = line.text.strip()
        if len(text) > 16:
            return False
        label = bool(_COORDINATE_LABEL_RE.match(text))
        for d in diagrams:
            cell = (d.bbox[2] - d.bbox[0]) / 8
            margin = 1.3 * cell if label else 0.0
            zone = (d.bbox[0] - 14 - margin, d.bbox[1] - 4 - margin, d.bbox[2] + 4 + margin, d.bbox[3] + 14 + margin)
            if overlap_ratio(box, zone) > 0.9 and (label or d.source == "cnn"):
                return True
        return False

    boxes: List[_Line] = [l for l in lines if not inside_diagram(l)]
    for d in diagrams:
        boxes.append(
            _Line(x0=d.bbox[0], y0=d.bbox[1], x1=d.bbox[2], y1=d.bbox[3], chars=[], bold=[], size=0.0, diagram=d)
        )

    ordered = _merge_fragments(_order_boxes(boxes, [0]))
    elements = _build_page_elements(page_no, ordered)

    index = 0
    for el in elements:
        if isinstance(el, DiagramElement):
            index += 1
            el.index = index

    sizes: Counter = Counter()
    for l in lines:
        sizes[l.size] += len(l.chars)
    dominant = sizes.most_common(1)[0][0] if sizes else 0.0
    plain = "\n".join(el.text for el in elements if isinstance(el, Paragraph))
    return elements, plain, dominant


_WORD_RE = re.compile(r"[^\W\d_]+(?:-[^\W\d_]+)*")
_SUFFIXES = ("s", "es", "d", "ed", "ing", "ly", "er")


def _known_word(word: str, words: Counter) -> bool:
    if words[word]:
        return True
    for suffix in _SUFFIXES:
        stem = word[:-len(suffix)]
        if words[word + suffix] or (word.endswith(suffix) and len(stem) >= 3 and (words[stem] or words[stem + "e"])):
            return True
    return False


def join_line_hyphens(paragraphs: Sequence[Paragraph]) -> None:
    words: Counter = Counter()
    for para in paragraphs:
        for match in _WORD_RE.finditer(para.text):
            if not any(match.start() < index < match.end() for index in para.breaks):
                words[match.group().lower()] += 1
    for para in paragraphs:
        for index in sorted(para.breaks, reverse=True):
            head = re.search(r"[^\W\d_]+$", para.text[:index])
            tail = re.match(r"[^\W\d_]+", para.text[index + 1:])
            if head and tail:
                joined = head.group() + tail.group()
                if _known_word(joined.lower(), words) and not words[f"{head.group()}-{tail.group()}".lower()]:
                    para.text = para.text[:index] + para.text[index + 1:]
                    del para.bold[index]
        para.breaks = []


def page_text_char_count(page, page_dict=None) -> int:
    count = 0
    if page_dict is None:
        page_dict = page.get_text("dict")
    diagram_fonts = page_diagram_fonts(page_dict)
    for block in page_dict.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                if span.get("font", "") in diagram_fonts:
                    continue
                count += sum(1 for ch in span.get("text", "") if ch.isalnum())
    return count


def page_has_text_layer(page, page_dict=None) -> bool:
    if page_dict is None:
        page_dict = page.get_text("dict")
    count = page_text_char_count(page, page_dict)
    if count >= MIN_TEXT_CHARS:
        return True
    if page_diagram_fonts(page_dict):
        return True
    if count == 0:
        return False
    page_area = max(1.0, float(page.rect.width) * float(page.rect.height))
    for block in page_dict.get("blocks", []):
        if block.get("type") == 1:
            x0, y0, x1, y1 = block["bbox"]
            if (x1 - x0) * (y1 - y0) >= 0.4 * page_area:
                return False
    return True


def page_text_is_invisible(page) -> bool:
    try:
        spans = page.get_texttrace()
    except Exception:
        return False
    hidden = shown = 0
    for span in spans:
        count = len(span.get("chars", ()))
        if span.get("type") == 3 or span.get("opacity", 1.0) == 0:
            hidden += count
        else:
            shown += count
    return hidden >= MIN_TEXT_CHARS and hidden >= 4 * shown


_DIAGRAM_MARK_RE = re.compile(r"^\W*\[\s*DIAGRAM([^\]]*)\]\W*$", re.IGNORECASE)
_EMPTY_MARK_RE = re.compile(r"^\W*\[\s*EMPTY\s*\]\W*$", re.IGNORECASE)
_BOLD_SPLIT_RE = re.compile(r"(\*\*)")


def count_diagram_marks(markup: str) -> int:
    return sum(1 for line in (markup or "").splitlines() if _DIAGRAM_MARK_RE.match(line.strip()))


def diagram_mark_boxes(markup: str) -> List[Tuple[int, int, int, int]]:
    boxes = []
    for line in (markup or "").splitlines():
        match = _DIAGRAM_MARK_RE.match(line.strip())
        if match:
            numbers = [int(n) for n in re.findall(r"\d+", match.group(1))]
            if len(numbers) >= 4:
                boxes.append(tuple(numbers[:4]))
    return boxes


def order_boards_for_reading(boards: List[Tuple[BBox, str, float]], page_width: float) -> List[Tuple[BBox, str, float]]:
    def side_by_side(a: BBox, b: BBox) -> bool:
        overlap = min(a[3], b[3]) - max(a[1], b[1])
        return overlap > 0.5 * min(a[3] - a[1], b[3] - b[1]) and (a[2] <= b[0] or b[2] <= a[0])

    two_columns = any(side_by_side(a[0], b[0]) for i, a in enumerate(boards) for b in boards[i + 1 :])
    if not two_columns:
        return sorted(boards, key=lambda b: (b[0][1], b[0][0]))
    mid = page_width / 2
    left = sorted((b for b in boards if (b[0][0] + b[0][2]) / 2 < mid), key=lambda b: b[0][1])
    right = sorted((b for b in boards if (b[0][0] + b[0][2]) / 2 >= mid), key=lambda b: b[0][1])
    return left + right


def _styled(text: str) -> Tuple[str, List[bool]]:
    chars: List[str] = []
    bold: List[bool] = []
    on = False
    for part in _BOLD_SPLIT_RE.split(text):
        if part == "**":
            on = not on
            continue
        clean = normalize_glyphs(part)
        chars.extend(clean)
        bold.extend([on] * len(clean))
    return "".join(chars), bold


def elements_from_markup(
    markup: str,
    page_no: int,
    boards: Optional[List[Tuple[BBox, str, float]]] = None,
    page_width: float = 600.0,
    body_size: float = 10.0,
    page_height: float = 800.0,
) -> List[Element]:
    remaining = order_boards_for_reading(list(boards or []), page_width)
    elements: List[Element] = []

    def add_board(spec: str = "") -> None:
        if not remaining:
            return
        pick = 0
        numbers = [int(n) for n in re.findall(r"\d+", spec)]
        if len(numbers) >= 4:
            ymin, xmin, ymax, xmax = numbers[:4]
            cx = (xmin + xmax) / 2000.0 * page_width
            cy = (ymin + ymax) / 2000.0 * page_height
            pick = min(
                range(len(remaining)),
                key=lambda i: (
                    ((remaining[i][0][0] + remaining[i][0][2]) / 2 - cx) ** 2
                    + ((remaining[i][0][1] + remaining[i][0][3]) / 2 - cy) ** 2
                ),
            )
        bbox, placement, confidence = remaining.pop(pick)
        elements.append(
            DiagramElement(page=page_no, placement=placement, bbox=bbox, source="cnn", confidence=confidence)
        )

    buffer: List[str] = []

    def flush() -> None:
        if not buffer:
            return
        raw = " ".join(buffer).strip()
        buffer.clear()
        heading = raw.startswith("#")
        if heading:
            raw = raw.lstrip("#").strip()
        text, bold = _styled(raw)
        stripped = text.strip()
        if not stripped:
            return
        lead = len(text) - len(text.lstrip())
        text, bold = stripped, bold[lead : lead + len(stripped)]
        if heading:
            bold = [True] * len(text)
        elements.append(
            Paragraph(
                page=page_no, text=text, bold=bold, size=body_size * (1.3 if heading else 1.0),
                n_lines=1, heading_hint=heading,
            )
        )

    for line in (markup or "").splitlines():
        stripped = line.strip()
        if not stripped or _EMPTY_MARK_RE.match(stripped):
            flush()
        elif _DIAGRAM_MARK_RE.match(stripped):
            flush()
            add_board(_DIAGRAM_MARK_RE.match(stripped).group(1))
        elif stripped.startswith("#"):
            flush()
            buffer.append(stripped)
            flush()
        else:
            buffer.append(stripped)
    flush()

    while remaining:
        add_board()

    index = 0
    for el in elements:
        if isinstance(el, DiagramElement):
            index += 1
            el.index = index
    return elements
