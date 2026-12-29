from __future__ import annotations

import io
import re
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Dict, List, Optional, Tuple

import fitz

from app.core import config
from app.services import llm_service
from app.services.book_contents_service import extract_book_contents
from app.services.book_layout_service import (
    DiagramElement,
    Element,
    Paragraph,
    count_diagram_marks,
    diagram_mark_boxes,
    elements_from_markup,
    extract_page_elements,
    join_line_hyphens,
    order_boards_for_reading,
    page_has_text_layer,
    page_text_is_invisible,
)
from app.services.game_tree_service import BuildResult, build_games
from app.services.pdf_service import (
    MIN_SCAN_GLYPHS, count_glyph_shapes, detect_embedded_diagrams, detect_vision_diagrams, render_page,
)
from app.services.study_export_service import export_book_pages, export_study

Board = Tuple[Tuple[float, float, float, float], str, float]


def _page_png(page, dpi: int = 150) -> bytes:
    buffer = io.BytesIO()
    render_page(page, dpi).save(buffer, format="PNG")
    return buffer.getvalue()


def _diagram_only_elements(page_no: int, boards: List[Board], page_width: float) -> List[Element]:
    elements: List[Element] = []
    for index, (bbox, placement, confidence) in enumerate(order_boards_for_reading(boards, page_width), 1):
        elements.append(
            DiagramElement(
                page=page_no, placement=placement, bbox=bbox, source="cnn", confidence=confidence, index=index
            )
        )
    return elements


def _make_repair_hook(meta: dict) -> Optional[Callable]:
    if not (config.LLM_REPAIR_UNPLACED and llm_service.llm_configured()):
        return None
    cache: Dict[Tuple[str, str], Optional[str]] = {}
    state = {"calls": 0, "failures": 0}

    def hook(fen: str, token: str, context: str, legal_sans: List[str]) -> Optional[str]:
        key = (fen, token)
        if key in cache:
            return cache[key]
        if state["calls"] >= config.LLM_MAX_REPAIR_CALLS or state["failures"] >= 2:
            return None
        state["calls"] += 1
        meta["llm_calls"] += 1
        try:
            answer = llm_service.suggest_move_repair(fen, token, context, legal_sans)
        except llm_service.LLMError as exc:
            state["failures"] += 1
            meta["warnings"].append(f"Move repair unavailable: {exc}")
            answer = None
        cache[key] = answer
        return answer

    return hook


def _vision_enabled() -> bool:
    if not (config.LLM_VISION_TRANSCRIBE and llm_service.llm_configured()):
        return False
    return not config.USE_LOCAL_LLM or config.OLLAMA_VISION_TRANSCRIBE


def _vision_off_reason() -> str:
    if config.LLM_VISION_TRANSCRIBE and llm_service.llm_configured() and config.USE_LOCAL_LLM:
        return (
            "is not done with a local Ollama model by default (small vision models invent page text; "
            "use Gemini, or set OLLAMA_VISION_TRANSCRIBE=true to try)"
        )
    return "is off"


_WORD_RE = re.compile(r"[^\W\d_]{4,}")
MIN_WORDS_TO_COMPARE = 8
MIN_OCR_WORD_OVERLAP = 0.4


def _marks_on_boards(markup: str, boards: List[Board], width: float, height: float) -> Tuple[int, int]:
    boxed = grounded = 0
    for ymin, xmin, ymax, xmax in diagram_mark_boxes(markup):
        boxed += 1
        x0, x1 = xmin / 1000.0 * width, xmax / 1000.0 * width
        y0, y1 = ymin / 1000.0 * height, ymax / 1000.0 * height
        cx, cy, area = (x0 + x1) / 2, (y0 + y1) / 2, abs(x1 - x0) * abs(y1 - y0)
        for (bx0, by0, bx1, by1), _placement, _confidence in boards:
            board_area = max((bx1 - bx0) * (by1 - by0), 1.0)
            if bx0 <= cx <= bx1 and by0 <= cy <= by1 and 0.3 <= area / board_area <= 3.5:
                grounded += 1
                break
    return boxed, grounded


def _transcription_problem(
    markup: str,
    boards: List[Board],
    ocr_text: str = "",
    width: float = 600.0,
    height: float = 800.0,
) -> Optional[str]:
    marks = count_diagram_marks(markup)
    if len(boards) >= 2 and marks == 0:
        return f"it shows no diagram where the page has {len(boards)}"
    if marks > 2 * len(boards) + 2:
        return f"it shows {marks} diagrams where the page has {len(boards)}"
    if boards:
        boxed, grounded = _marks_on_boards(markup, boards, width, height)
        if boxed and grounded * 2 < boxed:
            return f"only {grounded} of the {boxed} diagrams it locates are where the page has one"
    if ocr_text:
        said = {w.lower() for w in _WORD_RE.findall(markup)}
        known = {w.lower() for w in _WORD_RE.findall(ocr_text)}
        if len(said) >= MIN_WORDS_TO_COMPARE and len(known) >= MIN_WORDS_TO_COMPARE:
            overlap = len(said & known) / len(said)
            if overlap < MIN_OCR_WORD_OVERLAP:
                return f"only {overlap:.0%} of its words occur in the page's OCR text"
    return None


def _page_ranges(pages: List[int]) -> str:
    pages = sorted(pages)
    parts: List[str] = []
    start = prev = pages[0]
    for page_no in pages[1:] + [None]:
        if page_no is not None and page_no == prev + 1:
            prev = page_no
            continue
        parts.append(str(start) if start == prev else f"{start}-{prev}")
        if page_no is not None:
            start = prev = page_no
    return ", ".join(parts)


def _transcribe_scanned_pages(
    doc,
    scanned: List[int],
    meta: dict,
    boards: Optional[Dict[int, List[Board]]] = None,
    ocr_text: Optional[Dict[int, str]] = None,
) -> Dict[int, str]:
    if not scanned:
        return {}
    if not _vision_enabled():
        meta["warnings"].append(
            f"{len(scanned)} page(s) have no text layer and LLM transcription {_vision_off_reason()}: "
            "only their diagrams were read."
        )
        return {}

    todo = scanned[: config.LLM_MAX_VISION_PAGES]
    if len(scanned) > len(todo):
        meta["warnings"].append(
            f"Only the first {len(todo)} of {len(scanned)} scanned pages were transcribed "
            "(LLM_MAX_VISION_PAGES)."
        )
    images = {page_no: _page_png(doc[page_no - 1]) for page_no in todo}

    def work(page_no: int) -> Tuple[int, Optional[str], Optional[str]]:
        try:
            return page_no, llm_service.transcribe_page(images[page_no]), None
        except llm_service.LLMError as exc:
            return page_no, None, str(exc)

    markup: Dict[int, str] = {}
    workers = 1 if config.USE_LOCAL_LLM else 4
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for page_no, text, error in pool.map(work, todo):
            meta["llm_calls"] += 1
            if text is None:
                meta["warnings"].append(f"Page {page_no} could not be transcribed: {error}")
                continue
            page_boards = (boards or {}).get(page_no, [])
            rect = doc[page_no - 1].rect
            problem = _transcription_problem(
                text, page_boards, (ocr_text or {}).get(page_no, ""), float(rect.width), float(rect.height)
            )
            if problem:
                meta["warnings"].append(
                    f"Page {page_no}: the LLM transcription was discarded ({problem}); "
                    "its text was not read from the image."
                )
                continue
            marks = count_diagram_marks(text)
            if marks != len(page_boards):
                meta["warnings"].append(
                    f"Page {page_no}: the transcription shows {marks} diagram(s), the image model found "
                    f"{len(page_boards)}; text next to a diagram may be attached to the wrong one."
                )
            markup[page_no] = text
            meta["pages_transcribed"].append(page_no)
    if markup:
        meta["warnings"].append(
            f"Page(s) {_page_ranges(list(markup))} are scans: their text was read from the page image by "
            f"{llm_service.backend_name()} and could not be checked against a text layer."
        )
    return markup


def process_pdf_to_study(pdf_path: str, *, on_built: Optional[Callable[[BuildResult], None]] = None) -> dict:
    doc = fitz.open(pdf_path)
    try:
        return _process_document(doc, on_built=on_built)
    finally:
        doc.close()


def _process_document(doc, *, on_built: Optional[Callable[[BuildResult], None]] = None) -> dict:
    started = time.time()
    page_count = min(len(doc), config.MAX_PAGES)
    meta = {
        "pages": page_count,
        "pages_without_text": [],
        "pages_transcribed": [],
        "pages_ocr_layer": [],
        "llm_backend": None,
        "llm_calls": 0,
        "warnings": [],
    }
    if len(doc) > page_count:
        meta["warnings"].append(f"Only the first {page_count} of {len(doc)} pages were processed.")

    vision_ok = _vision_enabled()

    page_elements: Dict[int, List[Element]] = {}
    scanned_boards: Dict[int, List[Board]] = {}
    ocr_text: Dict[int, str] = {}
    readable_scans: List[int] = []
    sizes: Counter = Counter()
    raster_cache = {}
    for page_no in range(1, page_count + 1):
        page = doc[page_no - 1]
        if page.rotation:
            page.remove_rotation()
        page_dict = page.get_text("dict")
        if page_has_text_layer(page, page_dict):
            raster = [
                DiagramElement(page=page_no, placement=placement, bbox=bbox, source="cnn",
                               confidence=confidence, playable=playable)
                for bbox, placement, confidence, playable in detect_embedded_diagrams(page, raster_cache)
            ] if any(block["type"] == 1 for block in page_dict["blocks"]) else []
            elements, plain, size = extract_page_elements(
                page, page_no, diagram_detector=detect_vision_diagrams, page_dict=page_dict, raster_diagrams=raster,
            )
            page_elements[page_no] = elements
            sizes[size] += len(plain)
            if page_text_is_invisible(page):
                meta["pages_ocr_layer"].append(page_no)
                if vision_ok:
                    scanned_boards[page_no] = [(el.bbox, el.placement, el.confidence) for el in elements
                                               if isinstance(el, DiagramElement) and el.playable]
                    ocr_text[page_no] = plain
                    readable_scans.append(page_no)
        else:
            meta["pages_without_text"].append(page_no)
            scanned_boards[page_no] = detect_vision_diagrams(page, [])
            if count_glyph_shapes(page) >= MIN_SCAN_GLYPHS:
                readable_scans.append(page_no)
    body_size = sizes.most_common(1)[0][0] if sizes else 10.0

    markup = _transcribe_scanned_pages(doc, readable_scans, meta, scanned_boards, ocr_text)
    for page_no in sorted(scanned_boards):
        boards = scanned_boards[page_no]
        rect = doc[page_no - 1].rect
        width = float(rect.width)
        if page_no in markup:
            page_elements[page_no] = elements_from_markup(
                markup[page_no], page_no, boards, width, body_size, float(rect.height)
            )
        elif page_no not in page_elements:
            page_elements[page_no] = _diagram_only_elements(page_no, boards, width)
    if meta["pages_ocr_layer"] and not vision_ok:
        meta["warnings"].append(
            f"{len(meta['pages_ocr_layer'])} page(s) are scans with an OCR text layer and LLM transcription "
            f"{_vision_off_reason()}: moves were read from the OCR text, which has no bold main line and "
            "may garble pieces."
        )

    elements: List[Element] = []
    for page_no in range(1, page_count + 1):
        elements.extend(page_elements.get(page_no, []))
    join_line_hyphens([element for element in elements if isinstance(element, Paragraph)])

    illustrations = [element for element in elements if isinstance(element, DiagramElement) and not element.playable]
    study_elements = [element for element in elements if not isinstance(element, DiagramElement) or element.playable]
    result = build_games(study_elements, body_size=body_size, repair_hook=_make_repair_hook(meta))

    if result.failed_pages:
        meta["warnings"].append(
            f"A paragraph on page(s) {_page_ranges(sorted(set(result.failed_pages)))} could not be analysed: "
            "its text is shown, its moves are not on the board."
        )

    meta["illustrations"] = len(illustrations)
    if meta["llm_calls"]:
        meta["llm_backend"] = llm_service.backend_name()
    meta["elapsed_s"] = round(time.time() - started, 2)
    study = export_study(result, meta)
    title = " ".join((doc.metadata.get("title") or "").split())
    if title:
        study["title"] = title
    study["outline"] = extract_book_contents(doc, page_count)
    study["book_pages"] = export_book_pages(result, {n: page_elements[n] for n in range(1, page_count + 1)})
    if on_built is not None:
        on_built(result)

    summary = study["summary"]
    print(
        f"Analysed {page_count} page(s) in {meta['elapsed_s']}s: {summary['games']} game(s), "
        f"{summary['positions']} bare position(s), {summary['moves_placed']}/{summary['moves_in_text']} moves placed, "
        f"{summary['diagrams_confirmed']}/{summary['diagrams']} diagrams confirmed, "
        f"{summary['repaired']} repaired, {meta['llm_calls']} LLM call(s)."
    )
    return study
