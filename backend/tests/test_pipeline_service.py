import io
import json
import sys
from types import SimpleNamespace

import fitz
import pytest
from PIL import Image, ImageDraw

from app.core import config
from app.schemas.study import StudyResponse
from app.services import llm_service, pipeline_service
from app.services.pipeline_service import _make_repair_hook, process_pdf_to_study
from tests.helpers import (
    FIXTURES,
    QC_3_PAGES,
    QC_FULL,
    SHORT_LJUBOJEVIC,
    WORKBOOK,
    needs_qc_3_pages,
    needs_qc_full,
    needs_workbook,
)

BOARD = "r1bq1rk1/pp2ppbp/2np1np1/8/3NP3/2N1BP2/PPPQ2PP/R3KB1R"


def main_line(game):
    nodes = {n["id"]: n for n in game["nodes"]}
    return [nodes[i]["san"] for i in game["main_line"]]


@pytest.fixture
def no_llm(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("the LLM must not be called for this PDF")

    monkeypatch.setattr(llm_service, "call_llm", forbidden)
    monkeypatch.setattr(llm_service, "call_gemini", forbidden)
    monkeypatch.setattr(llm_service, "call_ollama", forbidden)


@pytest.fixture
def no_cnn(monkeypatch):
    monkeypatch.setattr(pipeline_service, "detect_vision_diagrams", lambda page, skip=(), **kw: [])


@pytest.fixture
def llm_on(monkeypatch):
    monkeypatch.setattr(config, "USE_LOCAL_LLM", False)
    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(config, "LLM_VISION_TRANSCRIBE", True)
    monkeypatch.setattr(config, "LLM_REPAIR_UNPLACED", False)


def text_pdf(tmp_path, pages):
    doc = fitz.open()
    for lines in pages:
        page = doc.new_page()
        y = 90
        for text, bold in lines:
            page.insert_text((72, y), text, fontname="hebo" if bold else "helv", fontsize=11)
            y += 28
    path = tmp_path / "book.pdf"
    doc.save(path)
    return str(path)


def test_book_pages_keep_unattached_prose_and_navigate_by_pdf_destinations(tmp_path, no_llm, no_cnn):
    with fitz.open() as doc:
        for _ in range(3):
            doc.new_page(width=600, height=800)
        toc = doc[0]
        toc.insert_text((230, 46), "Table of Contents")
        toc.insert_text((280, 100), "Part I")
        toc.insert_text((32, 132), "First chapter")
        toc.insert_text((32, 155), "Second chapter")
        toc.insert_link({"kind": fitz.LINK_GOTO, "from": fitz.Rect(31, 120, 146, 134), "page": 1})
        toc.insert_link({"kind": fitz.LINK_GOTO, "from": fitz.Rect(31, 144, 146, 156), "page": 2})
        doc.set_toc([[1, "First chapter", 2], [1, "Second chapter", 3]])
        doc[1].insert_text((32, 38), "The first line belongs to the chapter.")
        doc[1].insert_text((32, 756), "The last line belongs to it too.")
        doc[2].insert_text((32, 38), "A chapter without a chess game.")
        path = tmp_path / "contents.pdf"
        doc.save(path)

    study = process_pdf_to_study(str(path))
    assert study["games"] == []
    assert [(entry["title"], entry["page"]) for entry in study["outline"]] == [
        ("Part I", 2), ("First chapter", 2), ("Second chapter", 3),
    ]
    assert [segment["text"] for segment in study["book_pages"][1]["content"] if "text" in segment] == [
        "The first line belongs to the chapter.", "The last line belongs to it too.",
    ]
    assert study["book_pages"][2]["content"][0]["text"] == "A chapter without a chess game."


def test_framed_image_diagram_without_kings_remains_an_illustration(tmp_path, monkeypatch, no_llm, no_cnn):
    image = Image.new("RGB", (352, 352), "white")
    draw = ImageDraw.Draw(image)
    for row in range(8):
        for col in range(8):
            x, y = 32 + col * 36, 32 + row * 36
            draw.rectangle((x, y, x + 35, y + 35), fill="#896d54" if (row + col) % 2 else "#fff4d8")
    draw.rectangle((26, 26, 325, 325), outline="black", width=4)
    encoded = io.BytesIO()
    image.save(encoded, format="PNG")

    def predict(squares):
        assert len(squares) == 64
        return ["empty"] * 35 + ["P"] + ["empty"] * 28, .99

    monkeypatch.setitem(sys.modules, "app.services.model_service", SimpleNamespace(predict_squares=predict))
    path = tmp_path / "diagram.pdf"
    with fitz.open() as doc:
        page = doc.new_page()
        page.insert_text((72, 90), "An example of a pawn's range.")
        page.insert_image(fitz.Rect(72, 120, 336, 384), stream=encoded.getvalue())
        doc.save(path)

    study = process_pdf_to_study(str(path))
    assert study["games"] == []
    assert study["summary"]["illustrations"] == 1
    diagram = next(seg for seg in study["book_pages"][0]["content"] if seg["type"] == "diagram")
    assert diagram["fen"] == "8/8/8/8/3P4/8/8/8 w - - 0 1"
    assert "game_id" not in diagram


def test_text_pdf_is_parsed_without_any_llm_call(tmp_path, no_llm, no_cnn):
    path = text_pdf(tmp_path, [
        [
            ("Smith - Jones", True),
            ("1.e4 e5 2.Nf3 Nc6 3.Bb5 a6", True),
            ("The Ruy Lopez. Instead 3...Nf6 4.O-O Nxe4 is the Berlin.", False),
            ("4.Ba4 Nf6", True),
        ],
        [
            ("5.O-O Be7 6.Re1 b5", True),
            ("Black gains space on the queenside.", False),
            ("7.Bb3 d6 1-0", True),
        ],
    ])
    study = process_pdf_to_study(path)
    StudyResponse.model_validate(study)

    assert len(study["games"]) == 1
    game = study["games"][0]
    assert game["title"] == "Smith - Jones" and game["result"] == "1-0"
    assert (game["start_page"], game["end_page"]) == (1, 2)
    assert main_line(game) == ["e4", "e5", "Nf3", "Nc6", "Bb5", "a6", "Ba4", "Nf6", "O-O", "Be7", "Re1", "b5", "Bb3", "d6"]
    side = [n["label"] for n in game["nodes"] if not n["is_main"]]
    assert side == ["3...Nf6", "4.O-O", "4...Nxe4"]
    note = next(n for n in game["nodes"] if n["label"] == "6...b5")["comment"]
    assert note == "Black gains space on the queenside."

    summary = study["summary"]
    assert summary["llm_calls"] == 0 and summary["llm_backend"] is None
    assert summary["pages"] == 2 and summary["unplaced"] == 0 and summary["main_line_in_bold"] is True
    assert summary["pages_without_text"] == [] and summary["warnings"] == []


def test_empty_pdf_gives_an_empty_study(tmp_path, no_llm, no_cnn):
    doc = fitz.open()
    doc.new_page()
    path = tmp_path / "blank.pdf"
    doc.save(path)
    study = process_pdf_to_study(str(path))

    StudyResponse.model_validate(study)
    assert study["games"] == [] and study["summary"]["llm_calls"] == 0
    assert study["summary"]["pages_without_text"] == [1]


def test_page_limit_is_reported(tmp_path, no_llm, no_cnn, monkeypatch):
    monkeypatch.setattr(config, "MAX_PAGES", 1)
    path = text_pdf(tmp_path, [[("1.e4 e5 2.Nf3 Nc6", True)], [("3.Bb5 a6", True)]])
    study = process_pdf_to_study(path)

    assert main_line(study["games"][0]) == ["e4", "e5", "Nf3", "Nc6"]
    assert study["summary"]["pages"] == 1
    assert any("first 1 of 2 pages" in w for w in study["summary"]["warnings"])


def scanned_pdf(tmp_path, pages=1):
    doc = fitz.open()
    for _ in range(pages):
        doc.new_page(width=600, height=800)
    path = tmp_path / "scan.pdf"
    doc.save(path)
    return str(path)


@pytest.fixture
def scan_env(monkeypatch):
    monkeypatch.setattr(
        pipeline_service, "detect_vision_diagrams",
        lambda page, skip=(), **kw: [((100.0, 200.0, 300.0, 400.0), BOARD, 0.97)],
    )
    monkeypatch.setattr(pipeline_service, "count_glyph_shapes", lambda page, **kw: 900)


def test_scanned_page_is_transcribed_then_parsed_like_text(tmp_path, scan_env, llm_on, monkeypatch):
    markup = "\n\n".join([
        "# The Yugoslav Attack",
        "[DIAGRAM 250 166 500 500]",
        "**9.O-O-O d5** The main line. Worse is 9...Bd7 10.g4 with attack.",
        "**10.exd5 Nxd5**",
    ])
    seen = []
    monkeypatch.setattr(llm_service, "transcribe_page", lambda png: seen.append(png[:8]) or markup)

    study = process_pdf_to_study(scanned_pdf(tmp_path))
    StudyResponse.model_validate(study)
    game = study["games"][0]

    assert seen == [b"\x89PNG\r\n\x1a\n"]
    assert game["kind"] == "fragment" and game["title"] == "The Yugoslav Attack"
    assert game["start_fen"] == BOARD + " w KQ - 0 9"
    assert main_line(game) == ["O-O-O", "d5", "exd5", "Nxd5"]
    assert [n["label"] for n in game["nodes"] if not n["is_main"]] == ["9...Bd7", "10.g4"]
    summary = study["summary"]
    assert summary["pages_without_text"] == [1] and summary["pages_transcribed"] == [1]
    assert summary["llm_calls"] == 1 and summary["llm_backend"].startswith("gemini:")


def test_scanned_page_move_the_llm_invents_is_not_accepted_if_illegal(tmp_path, scan_env, llm_on, monkeypatch):
    markup = "[DIAGRAM]\n\n**9.O-O-O d5 10.Qxh7**"
    monkeypatch.setattr(llm_service, "transcribe_page", lambda png: markup)
    game = process_pdf_to_study(scanned_pdf(tmp_path))["games"][0]

    assert main_line(game) == ["O-O-O", "d5"]
    assert [u["text"] for u in game["unresolved"]] == ["10.Qxh7"]


def test_scanned_page_without_llm_keeps_the_diagram_and_warns(tmp_path, scan_env, monkeypatch, no_llm):
    monkeypatch.setattr(config, "USE_LOCAL_LLM", False)
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    study = process_pdf_to_study(scanned_pdf(tmp_path))

    assert [g["kind"] for g in study["games"]] == ["position"]
    assert study["games"][0]["start_fen"].startswith(BOARD)
    assert study["summary"]["llm_calls"] == 0 and study["summary"]["pages_transcribed"] == []
    assert any("no text layer" in w for w in study["summary"]["warnings"])


def test_failed_transcription_is_reported_not_fatal(tmp_path, scan_env, llm_on, monkeypatch):
    def fail(png):
        raise llm_service.LLMError("All Gemini models failed: 503")

    monkeypatch.setattr(llm_service, "transcribe_page", fail)
    study = process_pdf_to_study(scanned_pdf(tmp_path, pages=2))

    assert [g["kind"] for g in study["games"]] == ["position", "position"]
    assert study["summary"]["pages_transcribed"] == []
    assert sum("could not be transcribed" in w for w in study["summary"]["warnings"]) == 2


def test_transcription_that_ignores_the_pages_diagrams_is_discarded(tmp_path, llm_on, monkeypatch):
    boards = [((60.0, 100.0 + 300 * i, 260.0, 300.0 + 300 * i), BOARD, 0.97) for i in range(2)]
    monkeypatch.setattr(pipeline_service, "detect_vision_diagrams", lambda page, skip=(), **kw: boards)
    monkeypatch.setattr(pipeline_service, "count_glyph_shapes", lambda page, **kw: 900)
    invented = "# The Sicilian Defense\n\nThe Najdorf is characterized by 1...Nf6. The main move is 2.d4."
    monkeypatch.setattr(llm_service, "transcribe_page", lambda png: invented)

    study = process_pdf_to_study(scanned_pdf(tmp_path))
    summary = study["summary"]

    assert [g["kind"] for g in study["games"]] == ["position", "position"]
    assert "Sicilian" not in str(study["games"]) and summary["orphan_moves"] == []
    assert summary["pages_transcribed"] == [] and summary["llm_calls"] == 1
    assert any("transcription was discarded" in w for w in summary["warnings"])


def test_accepted_transcription_is_reported_as_unverified(tmp_path, scan_env, llm_on, monkeypatch):
    monkeypatch.setattr(llm_service, "transcribe_page", lambda png: "[DIAGRAM]\n\n**9.O-O-O d5**")
    summary = process_pdf_to_study(scanned_pdf(tmp_path, pages=2))["summary"]

    assert summary["pages_transcribed"] == [1, 2]
    assert any(w.startswith("Page(s) 1-2 are scans") and "gemini" in w for w in summary["warnings"])


def test_diagram_count_mismatch_is_reported(tmp_path, scan_env, llm_on, monkeypatch):
    monkeypatch.setattr(llm_service, "transcribe_page", lambda png: "[DIAGRAM]\n\nText.\n\n[DIAGRAM]\n\nMore text.")
    summary = process_pdf_to_study(scanned_pdf(tmp_path))["summary"]

    assert summary["pages_transcribed"] == [1]
    assert any("shows 2 diagram(s), the image model found 1" in w for w in summary["warnings"])


def test_local_model_does_not_transcribe_scans_unless_asked(tmp_path, scan_env, monkeypatch):
    monkeypatch.setattr(config, "USE_LOCAL_LLM", True)
    monkeypatch.setattr(config, "LLM_VISION_TRANSCRIBE", True)
    monkeypatch.setattr(config, "LLM_REPAIR_UNPLACED", False)
    monkeypatch.setattr(config, "OLLAMA_VISION_TRANSCRIBE", False)
    monkeypatch.setattr(llm_service, "transcribe_page", lambda png: pytest.fail("local vision is opt-in"))

    study = process_pdf_to_study(scanned_pdf(tmp_path))
    assert [g["kind"] for g in study["games"]] == ["position"]
    assert study["summary"]["llm_calls"] == 0
    assert any("OLLAMA_VISION_TRANSCRIBE" in w for w in study["summary"]["warnings"])

    monkeypatch.setattr(config, "OLLAMA_VISION_TRANSCRIBE", True)
    monkeypatch.setattr(llm_service, "transcribe_page", lambda png: "[DIAGRAM]\n\n**9.O-O-O d5**")
    study = process_pdf_to_study(scanned_pdf(tmp_path))
    assert main_line(study["games"][0]) == ["O-O-O", "d5"]
    assert study["summary"]["llm_backend"].startswith("ollama:")


def test_blank_or_photo_pages_are_not_sent_to_the_llm(tmp_path, llm_on, no_cnn, monkeypatch):
    monkeypatch.setattr(llm_service, "transcribe_page", lambda png: pytest.fail("blank page was transcribed"))
    study = process_pdf_to_study(scanned_pdf(tmp_path))
    assert study["summary"]["llm_calls"] == 0 and study["games"] == []


def test_vision_page_budget(tmp_path, scan_env, llm_on, monkeypatch):
    monkeypatch.setattr(config, "LLM_MAX_VISION_PAGES", 2)
    monkeypatch.setattr(llm_service, "transcribe_page", lambda png: "[DIAGRAM]")
    study = process_pdf_to_study(scanned_pdf(tmp_path, pages=3))

    assert study["summary"]["llm_calls"] == 2 and study["summary"]["pages_transcribed"] == [1, 2]
    assert any("first 2 of 3" in w for w in study["summary"]["warnings"])


def ocr_layer_pdf(tmp_path):
    doc = fitz.open()
    page = doc.new_page(width=600, height=800)
    page.insert_text((72, 100), "1.e4 e5 2.f3 c6 3.b5 a6 and some more recognised words", render_mode=3)
    path = tmp_path / "ocr.pdf"
    doc.save(path)
    return str(path)


def test_ocr_layer_scan_prefers_the_page_image(tmp_path, llm_on, no_cnn, monkeypatch):
    monkeypatch.setattr(llm_service, "transcribe_page", lambda png: "**1.e4 e5 2.Nf3 Nc6 3.Bb5 a6**")
    study = process_pdf_to_study(ocr_layer_pdf(tmp_path))

    assert main_line(study["games"][0]) == ["e4", "e5", "Nf3", "Nc6", "Bb5", "a6"]
    assert study["summary"]["pages_ocr_layer"] == [1] and study["summary"]["pages_transcribed"] == [1]


def test_ocr_layer_scan_rejects_a_transcription_unrelated_to_the_ocr_text(tmp_path, llm_on, no_cnn, monkeypatch):
    doc = fitz.open()
    page = doc.new_page(width=600, height=800)
    page.insert_text((72, 100), "Smith played the opening quickly and with great confidence", render_mode=3)
    page.insert_text((72, 130), "1.e4 e5 2.Nf3 Nc6 3.Bb5 a6 reaching a normal Spanish position", render_mode=3)
    path = tmp_path / "ocr.pdf"
    doc.save(path)
    invented = (
        "The Najdorf Variation remains the most popular and theoretically rich line of the Sicilian Defense, "
        "characterized by **1.d4 d5 2.c4**, which immediately challenges control of the centre."
    )
    monkeypatch.setattr(llm_service, "transcribe_page", lambda png: invented)

    study = process_pdf_to_study(str(path))

    assert main_line(study["games"][0]) == ["e4", "e5", "Nf3", "Nc6", "Bb5", "a6"]
    assert "Najdorf" not in str(study["games"])
    assert study["summary"]["pages_transcribed"] == []
    assert any("OCR text" in w and "discarded" in w for w in study["summary"]["warnings"])


def test_ocr_layer_scan_without_llm_falls_back_to_the_ocr_text_and_warns(tmp_path, no_llm, no_cnn, monkeypatch):
    monkeypatch.setattr(config, "USE_LOCAL_LLM", False)
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    study = process_pdf_to_study(ocr_layer_pdf(tmp_path))

    assert main_line(study["games"][0])[:2] == ["e4", "e5"]
    assert study["summary"]["pages_ocr_layer"] == [1]
    assert any("OCR text layer" in w for w in study["summary"]["warnings"])


def test_repair_hook_is_off_without_an_llm(monkeypatch):
    monkeypatch.setattr(config, "USE_LOCAL_LLM", False)
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    assert _make_repair_hook({"llm_calls": 0, "warnings": []}) is None
    monkeypatch.setattr(config, "GEMINI_API_KEY", "k")
    monkeypatch.setattr(config, "LLM_REPAIR_UNPLACED", False)
    assert _make_repair_hook({"llm_calls": 0, "warnings": []}) is None


def test_repair_hook_caches_counts_and_respects_the_budget(monkeypatch):
    monkeypatch.setattr(config, "USE_LOCAL_LLM", False)
    monkeypatch.setattr(config, "GEMINI_API_KEY", "k")
    monkeypatch.setattr(config, "LLM_REPAIR_UNPLACED", True)
    monkeypatch.setattr(config, "LLM_MAX_REPAIR_CALLS", 2)
    asked = []
    monkeypatch.setattr(
        llm_service, "suggest_move_repair",
        lambda fen, token, context, legal: asked.append(token) or "Re1",
    )
    meta = {"llm_calls": 0, "warnings": []}
    hook = _make_repair_hook(meta)

    assert hook("fen1", "6.Re2", "", ["Re1"]) == "Re1"
    assert hook("fen1", "6.Re2", "", ["Re1"]) == "Re1"
    assert hook("fen2", "7.Bb8", "", ["Bb3"]) == "Re1"
    assert hook("fen3", "8.c9", "", ["c3"]) is None
    assert asked == ["6.Re2", "7.Bb8"] and meta["llm_calls"] == 2


def test_repair_hook_stops_after_repeated_backend_failures(monkeypatch):
    monkeypatch.setattr(config, "USE_LOCAL_LLM", False)
    monkeypatch.setattr(config, "GEMINI_API_KEY", "k")
    monkeypatch.setattr(config, "LLM_REPAIR_UNPLACED", True)
    monkeypatch.setattr(config, "LLM_MAX_REPAIR_CALLS", 10)

    def fail(*args):
        raise llm_service.LLMError("down")

    monkeypatch.setattr(llm_service, "suggest_move_repair", fail)
    meta = {"llm_calls": 0, "warnings": []}
    hook = _make_repair_hook(meta)
    assert [hook(f"fen{i}", "6.Re2", "", ["Re1"]) for i in range(5)] == [None] * 5
    assert meta["llm_calls"] == 2 and len(meta["warnings"]) == 2


@needs_qc_3_pages
def test_real_pdf_pages_8_10_matches_the_stored_study(no_llm):
    study = process_pdf_to_study(str(QC_3_PAGES))
    StudyResponse.model_validate(study)
    expected = json.loads((FIXTURES / "qc_game_pages_8_10_study.json").read_text())
    study["summary"]["elapsed_s"] = 0.0

    game = study["games"][0]
    assert main_line(game) == SHORT_LJUBOJEVIC[:42]
    assert study["summary"]["moves_placed"] == study["summary"]["moves_in_text"] == 96
    assert study["summary"]["diagrams_confirmed"] == 7 and study["summary"]["llm_calls"] == 0
    for key in ("games", "positions"):
        assert study[key] == expected[key]
    assert {key: study["summary"][key] for key in expected["summary"]} == expected["summary"]
    assert [page["page"] for page in study["book_pages"]] == [1, 2, 3]
    assert sum(seg["type"] == "diagram" for page in study["book_pages"] for seg in page["content"]) == 7


@needs_qc_full
def test_real_pdf_full_game_to_the_last_move(no_llm):
    study = process_pdf_to_study(str(QC_FULL))
    StudyResponse.model_validate(study)
    summary = study["summary"]

    assert len(study["games"]) == 1
    game = study["games"][0]
    assert main_line(game) == SHORT_LJUBOJEVIC
    assert game["result"] == "1-0"
    assert summary["moves_placed"] == summary["moves_in_text"] == 208 and summary["unplaced"] == 0
    assert summary["diagrams"] == summary["diagrams_confirmed"] == 16
    assert summary["repaired"] == 0 and summary["llm_calls"] == 0
    assert summary["pages_without_text"] == [14] and summary["pages_transcribed"] == []


@needs_workbook
def test_real_workbook_positions_and_fragments(no_llm):
    study = process_pdf_to_study(str(WORKBOOK))
    StudyResponse.model_validate(study)
    summary = study["summary"]
    games = study["games"]

    fragments = [g for g in games if g["kind"] == "fragment"]
    assert [main_line(g) for g in fragments] == [["d4"], ["O-O"], ["Bxd7+"], ["Rh8+", "Kc7", "Rxa8"]]
    assert all(g["start_source"] == "diagram" for g in fragments)
    positions = [g for g in games if g["kind"] == "position"]
    assert len(positions) == 24
    exercises = positions[-20:]
    assert [g["title"] for g in exercises] == [f"Position {n}" for n in range(199, 219)]
    assert all(g["side_to_move_known"] for g in exercises)
    assert [g["start_fen"].split()[1] for g in exercises[:5]] == ["b", "w", "w", "w", "b"]
    assert summary["unplaced"] == 0 and summary["llm_calls"] == 0


def test_sideways_pages_are_read_like_upright_ones(tmp_path, no_llm, no_cnn):
    with fitz.open() as upright, fitz.open() as sideways:
        source = upright.new_page(width=800, height=600)
        left = ["1.e4 e5 2.Nf3 Nc6", "3.Bb5 a6 4.Ba4 Nf6", "5.O-O Be7 6.Re1 b5", "7.Bb3 d6 8.c3 O-O"]
        right = ["9.h3 Nb8 10.d4 Nbd7", "11.Nbd2 Bb7 12.Bc2 Re8", "13.Nf1 Bf8 14.Ng3 g6", "15.a4 c5 16.d5 c4"]
        for i, (a, b) in enumerate(zip(left, right)):
            source.insert_text((60, 120 + 14 * i), a, fontsize=11)
            source.insert_text((440, 120 + 14 * i), b, fontsize=11)
        page = sideways.new_page(width=600, height=800)
        page.show_pdf_page(page.rect, upright, 0, rotate=90)
        page.set_rotation(90)
        upright.save(tmp_path / "upright.pdf")
        sideways.save(tmp_path / "sideways.pdf")
    expected = process_pdf_to_study(str(tmp_path / "upright.pdf"))
    study = process_pdf_to_study(str(tmp_path / "sideways.pdf"))
    assert len(main_line(expected["games"][0])) == 32
    assert main_line(study["games"][0]) == main_line(expected["games"][0])
