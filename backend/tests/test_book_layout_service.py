import io

import fitz
import pytest
from PIL import Image, ImageDraw

from app.services.book_layout_service import (
    DiagramElement,
    Paragraph,
    elements_from_markup,
    extract_page_elements,
    join_line_hyphens,
    order_boards_for_reading,
    page_text_char_count,
    page_text_is_invisible,
)
from app.services.diagram_font_service import NIC
from app.services.game_tree_service import build_games
from app.services.pdf_service import detect_vision_diagrams
from tests.fake_page import FakePage
from tests.helpers import QC_3_PAGES, WORKBOOK, main_sans, needs_qc_3_pages, needs_workbook

BOARD_A = "6k1/5ppp/8/8/8/8/5PPP/3R2K1"
BOARD_B = "r2k4/8/8/8/8/8/2K4R/8"


def bold_text(par: Paragraph) -> str:
    return "".join(ch for ch, flag in zip(par.text, par.bold) if flag)


def make_pdf(build) -> fitz.Document:
    doc = fitz.open()
    build(doc)
    return fitz.open("pdf", doc.tobytes())


def test_bold_runs_and_paragraphs_from_a_text_layer():
    def build(doc):
        page = doc.new_page()
        page.insert_text((72, 100), "1.e4 e5 2.Nf3 Nc6", fontname="hebo", fontsize=11)
        page.insert_text((72, 130), "The Italian is next. Black could try 2...Nf6", fontname="helv", fontsize=11)
        page.insert_text((72, 144), "3.Nxe5 d6 with the Petroff, a solid defence.", fontname="helv", fontsize=11)
        page.insert_text((72, 174), "3.Bc4 Bc5", fontname="hebo", fontsize=11)

    doc = make_pdf(build)
    elements, plain, size = extract_page_elements(doc[0], 1)
    paras = [el for el in elements if isinstance(el, Paragraph)]

    assert [p.text for p in paras] == [
        "1.e4 e5 2.Nf3 Nc6",
        "The Italian is next. Black could try 2...Nf6 3.Nxe5 d6 with the Petroff, a solid defence.",
        "3.Bc4 Bc5",
    ]
    assert [p.all_bold for p in paras] == [True, False, True]
    assert bold_text(paras[1]) == ""
    assert round(size) == 11 and "Petroff" in plain

    game = build_games(elements, body_size=size).games[0]
    assert main_sans(game) == ["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5"]
    assert [n.san for n in game.nodes if n.parent is not None and not n.is_main] == ["Nf6", "Nxe5", "d6"]


def test_bold_moves_inside_a_normal_paragraph_keep_their_extent():
    def build(doc):
        page = doc.new_page()
        page.insert_text((72, 100), "12.Nxc6", fontname="hebo", fontsize=11)
        width = fitz.get_text_length("12.Nxc6", fontname="hebo", fontsize=11)
        page.insert_text((72 + width, 100), " An important decision for White here.", fontname="helv", fontsize=11)

    doc = make_pdf(build)
    paras = [el for el in extract_page_elements(doc[0], 1)[0] if isinstance(el, Paragraph)]
    assert len(paras) == 1
    assert paras[0].text == "12.Nxc6 An important decision for White here."
    assert bold_text(paras[0]).strip() == "12.Nxc6"


def test_two_columns_are_read_one_after_the_other():
    def build(doc):
        page = doc.new_page(width=600, height=800)
        left = ["Left column line one of the text", "left column line two of the text", "left column line three ends."]
        right = ["Right column line one of the text", "right column line two of the text", "right column line three ends."]
        for i, (a, b) in enumerate(zip(left, right)):
            page.insert_text((50, 100 + 14 * i), a, fontname="helv", fontsize=10)
            page.insert_text((320, 100 + 14 * i), b, fontname="helv", fontsize=10)

    doc = make_pdf(build)
    text = " ".join(el.text for el in extract_page_elements(doc[0], 1)[0] if isinstance(el, Paragraph))
    assert text.index("left column line three") < text.index("Right column line one")


def test_contents_keeps_page_numbers_with_their_titles():
    def build(doc):
        page = doc.new_page(width=600, height=800)
        page.insert_text((220, 40), "Table of Contents", fontsize=18)
        for i, label in enumerate(("Preface", "The first chapter", "The second chapter", "Appendix")):
            y = 79 + 22 * i
            page.insert_text((32, y), label, fontsize=15)
            page.insert_text((530, y), str(13 + i), fontsize=15)

    doc = make_pdf(build)
    _, text, _ = extract_page_elements(doc[0], 1)
    assert text.splitlines()[1:] == ["Preface 13", "The first chapter 14", "The second chapter 15", "Appendix 16"]


def test_invisible_ocr_layer_is_detected():
    def build(doc):
        hidden = doc.new_page()
        hidden.insert_text((72, 100), "1.e4 e5 2.Nf3 Nc6 3.Bb5 a6 4.Ba4 Nf6 hidden OCR text layer", render_mode=3)
        shown = doc.new_page()
        shown.insert_text((72, 100), "1.e4 e5 2.Nf3 Nc6 3.Bb5 a6 4.Ba4 Nf6 ordinary visible text")
        doc.new_page()

    doc = make_pdf(build)
    assert [page_text_is_invisible(page) for page in doc] == [True, False, False]
    assert page_text_char_count(doc[2]) == 0


@pytest.mark.parametrize("overlay", [False, True])
def test_image_board_with_font_diagrams_and_an_empty_grid(monkeypatch, overlay):
    import sys
    from types import SimpleNamespace

    text = FakePage().add_board(BOARD_A, x=60, y=85).add_board("8/8/8/8/8/8/8/8", NIC, x=60, y=335)
    image_box = (60, 335, 220, 495) if overlay else (330, 85, 490, 245)
    board_image = Image.new("RGB", (320, 320), "white")
    drawing = ImageDraw.Draw(board_image)
    for edge in range(0, 320, 40):
        drawing.line((edge, 0, edge, 319), fill="black", width=2)
        drawing.line((0, edge, 319, edge), fill="black", width=2)
    drawing.rectangle((0, 0, 319, 319), outline="black", width=3)
    drawing.ellipse((141, 5, 159, 35), fill="black")
    drawing.ellipse((101, 275, 119, 305), fill="black")
    encoded = io.BytesIO()
    board_image.save(encoded, format="PNG")
    predictions = []

    def predict(squares):
        predictions.append(len(squares))
        return [piece for token in BOARD_B.replace("/", "")
                for piece in (["empty"] * int(token) if token.isdigit() else [token])], 0.99

    monkeypatch.setitem(sys.modules, "app.services.model_service", SimpleNamespace(predict_squares=predict))
    with fitz.open() as doc:
        page = doc.new_page(width=600, height=800)
        page.insert_image(fitz.Rect(image_box), stream=encoded.getvalue())
        page_dict = text.get_text("dict")
        page_dict["blocks"].extend(page.get_text("dict")["blocks"])
        fake = SimpleNamespace(rect=page.rect, get_drawings=page.get_drawings, get_pixmap=page.get_pixmap)
        fake.get_text = lambda kind: text.get_text(kind)
        skip_boxes = []

        def detector(page, skip):
            skip_boxes.extend(skip)
            return detect_vision_diagrams(page, skip)

        elements, _, _ = extract_page_elements(fake, 1, diagram_detector=detector, page_dict=page_dict)

    diagrams = [element for element in elements if isinstance(element, DiagramElement)]
    assert sorted((diagram.source, diagram.placement) for diagram in diagrams) == [("cnn", BOARD_B), ("font", BOARD_A)]
    assert len(skip_boxes) == (1 if overlay else 2)
    assert predictions == [64]


def test_markup_gives_headings_bold_runs_and_diagrams_in_place():
    markup = "\n".join([
        "# Game 5",
        "",
        "**1.e4 e5 2.Nf3** A normal start,",
        "continued on the next printed line.",
        "",
        "[DIAGRAM 300 100 600 500]",
        "",
        "**2...Nc6** (or 2...Nf6)",
    ])
    elements = elements_from_markup(markup, 4, [((60, 240, 300, 480), BOARD_A, 0.97)], 600.0, 10.0, 800.0)

    assert [type(el).__name__ for el in elements] == ["Paragraph", "Paragraph", "DiagramElement", "Paragraph"]
    heading, first, board, second = elements
    assert heading.text == "Game 5" and heading.heading_hint and heading.all_bold
    assert first.text == "1.e4 e5 2.Nf3 A normal start, continued on the next printed line."
    assert bold_text(first) == "1.e4 e5 2.Nf3"
    assert (board.placement, board.source, board.index, board.page) == (BOARD_A, "cnn", 1, 4)
    assert bold_text(second) == "2...Nc6"
    assert all(len(p.text) == len(p.bold) for p in (heading, first, second))


def test_markup_box_picks_the_nearest_board():
    boards = [((320, 100, 520, 300), BOARD_B, 0.9), ((60, 100, 260, 300), BOARD_A, 0.9)]
    markup = "[DIAGRAM 125 533 375 866]\n\nRight caption\n\n[DIAGRAM 125 100 375 433]\n\nLeft caption"
    elements = elements_from_markup(markup, 1, boards, 600.0, 10.0, 800.0)
    assert [el.placement for el in elements if isinstance(el, DiagramElement)] == [BOARD_B, BOARD_A]


def test_markup_without_boxes_uses_reading_order_and_keeps_unmentioned_boards():
    boards = [((320, 100, 520, 300), BOARD_B, 0.9), ((60, 100, 260, 300), BOARD_A, 0.9)]
    elements = elements_from_markup("[DIAGRAM]\n\nOnly one marker", 1, boards, 600.0)
    assert [el.placement for el in elements if isinstance(el, DiagramElement)] == [BOARD_A, BOARD_B]
    assert [el.index for el in elements if isinstance(el, DiagramElement)] == [1, 2]


def test_markup_figurines_and_empty_pages():
    elements = elements_from_markup("**1.♘f3 ♞f6**", 1)
    assert elements[0].text == "1.Nf3 Nf6" and elements[0].all_bold
    assert elements_from_markup("[EMPTY]", 1) == []
    assert elements_from_markup("", 1) == []


def test_boards_reading_order():
    stacked = [((60, 400, 260, 600), "b", 1.0), ((60, 100, 260, 300), "a", 1.0)]
    assert [b[1] for b in order_boards_for_reading(stacked, 600)] == ["a", "b"]
    grid = [
        ((320, 100, 520, 300), "c", 1.0), ((60, 400, 260, 600), "b", 1.0),
        ((60, 100, 260, 300), "a", 1.0), ((320, 400, 520, 600), "d", 1.0),
    ]
    assert [b[1] for b in order_boards_for_reading(grid, 600)] == ["a", "b", "c", "d"]


@needs_qc_3_pages
def test_real_page_figurines_and_bold_main_line():
    doc = fitz.open(QC_3_PAGES)
    elements, plain, size = extract_page_elements(doc[0], 1)
    paras = [el for el in elements if isinstance(el, Paragraph)]

    opening = next(p for p in paras if p.text.startswith("1.e4"))
    assert opening.text.startswith("1.e4 c5 2.Nf3 d6 3.d4 cxd4 4.Nxd4 Nf6 5.Nc3 a6 6.Be3 e6 7.f3")
    assert opening.all_bold
    assert not any(ch in plain for ch in "¢£¤¥¦")
    assert sum(isinstance(el, DiagramElement) for el in elements) >= 1
    assert all(el.source == "font" for el in elements if isinstance(el, DiagramElement))


@needs_workbook
def test_real_workbook_page_keeps_each_exercise_with_its_diagram():
    doc = fitz.open(WORKBOOK)
    elements, _, _ = extract_page_elements(doc[18], 19)
    kinds = ["D" if isinstance(el, DiagramElement) else el.text[:12] for el in elements]
    first_board = kinds.index("D")
    assert kinds[first_board - 1].startswith("Ex.")
    assert kinds[first_board + 1].startswith("Answer")
    assert kinds.count("D") == 3
    assert [el.turn for el in elements if isinstance(el, DiagramElement)] == ["w", "b", "w"]
    assert not any("._._" in el.text for el in elements if isinstance(el, Paragraph))


def test_line_hyphens_are_removed_only_where_the_book_spells_the_word_whole():
    broken = "The posi-tion invites a counter-attack and over-protection."
    para = Paragraph(page=1, text=broken, bold=[False] * len(broken),
                     breaks=[broken.index("-"), broken.index("-attack"), broken.index("-protection")])
    whole = "A quiet position. A counter-attack follows."
    join_line_hyphens([para, Paragraph(page=2, text=whole, bold=[False] * len(whole))])

    assert para.text == "The position invites a counter-attack and over-protection."
    assert len(para.bold) == len(para.text) and para.breaks == []


def test_diagrams_in_both_columns_are_all_kept_in_reading_order():
    def build(doc):
        page = doc.new_page(width=600, height=800)
        for i in range(8):
            page.insert_text((50, 100 + 14 * i), f"left text above the board line {i}", fontsize=10)
            page.insert_text((50, 400 + 14 * i), f"left text below the board line {i}", fontsize=10)
        for i in range(24):
            page.insert_text((320, 100 + 14 * i), f"right text above the board line {i}", fontsize=10)

    doc = make_pdf(build)
    vision = [((80, 230, 230, 380), BOARD_A, 0.99), ((350, 460, 500, 610), BOARD_B, 0.99)]
    elements = extract_page_elements(doc[0], 1, vision)[0]
    boards = [el.placement for el in elements if isinstance(el, DiagramElement)]
    assert boards == [BOARD_A, BOARD_B]
    order = [el.placement if isinstance(el, DiagramElement) else el.text for el in elements]
    below = next(i for i, item in enumerate(order) if "left text below" in item)
    right = next(i for i, item in enumerate(order) if "right text above" in item)
    assert order.index(BOARD_A) < below < right < order.index(BOARD_B)
