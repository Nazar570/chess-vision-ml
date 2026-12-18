import fitz
import pytest

from app.services.diagram_font_service import (
    MARROQUIN,
    NIC,
    decode_font_diagrams,
    font_layout,
    is_diagram_font,
    page_diagram_fonts,
)
from tests.fake_page import FakePage, encode_rows
from tests.helpers import QC_3_PAGES, WORKBOOK, needs_qc_3_pages, needs_workbook

AFTER_7_F3 = "rnbqkb1r/1p3ppp/p2ppn2/8/3NP3/2N1BP2/PPP3PP/R2QKB1R"
ROOK_ENDING = "8/8/2k5/8/8/8/2K4R/r7"


def test_font_names():
    assert font_layout("Chess-Merida-Regular") is MARROQUIN
    assert font_layout("ABCDEF+ChessLeipzig") is MARROQUIN
    assert font_layout("NICRoest-Italic") is NIC
    assert not is_diagram_font("SPAriesFig-Bold") and not is_diagram_font("SPTimeFig-Roman")
    assert not is_diagram_font("TimesNewRomanPSMT") and not is_diagram_font("")


@pytest.mark.parametrize("layout", [MARROQUIN, NIC], ids=["marroquin", "nic"])
@pytest.mark.parametrize("placement", [AFTER_7_F3, ROOK_ENDING, "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR"])
def test_board_round_trip(layout, placement):
    diagrams = decode_font_diagrams(FakePage().add_board(placement, layout))
    assert [d.placement for d in diagrams] == [placement]
    assert diagrams[0].turn is None


def test_the_two_layouts_use_opposite_case_conventions():
    assert encode_rows(ROOK_ENDING, MARROQUIN)[7][0] == "T"
    assert encode_rows(ROOK_ENDING, NIC)[7][0] == "t"


def test_glyph_on_the_wrong_square_colour_rejects_the_board():
    rows = encode_rows(AFTER_7_F3, MARROQUIN)
    rows[0] = rows[0][0].swapcase() + rows[0][1:]
    assert decode_font_diagrams(FakePage().add_board(AFTER_7_F3, rows=rows)) == []


def test_two_boards_side_by_side_are_separated():
    page = FakePage().add_board(AFTER_7_F3, x=60).add_board(ROOK_ENDING, x=320)
    assert [d.placement for d in decode_font_diagrams(page)] == [AFTER_7_F3, ROOK_ENDING]


@pytest.mark.parametrize("glyph,turn", [("\x86", "w"), ("\x84", "b"), ("\uf086", "w")])
def test_wingdings_marker_beside_the_board_gives_the_side_to_move(glyph, turn):
    page = FakePage().add_board(ROOK_ENDING, NIC).add_text(glyph, "Wingdings-Regular", 270, 170)
    assert decode_font_diagrams(page)[0].turn == turn


def test_marker_far_from_the_board_is_ignored():
    page = FakePage().add_board(ROOK_ENDING, NIC).add_text("\x84", "Wingdings-Regular", 500, 600)
    assert decode_font_diagrams(page)[0].turn is None


def test_unknown_font_is_recognised_by_its_board_rows():
    page = FakePage()
    for r, row in enumerate(encode_rows(AFTER_7_F3, NIC)):
        page.add_text(row, "XYZABC+Unnamed7", 100, 100 + r * 20, size=20, advance=20)
    page.add_text("Some ordinary sentence.", "Times-Roman", 100, 300)
    assert page_diagram_fonts(page.get_text("dict")) == {"XYZABC+Unnamed7": NIC}
    assert [d.placement for d in decode_font_diagrams(page)] == [AFTER_7_F3]


def test_page_without_diagram_font_has_no_font_diagrams():
    assert decode_font_diagrams(FakePage().add_text("1.e4 e5 2.Nf3", "Times-Roman", 50, 50)) == []


@needs_qc_3_pages
def test_real_merida_diagrams():
    doc = fitz.open(QC_3_PAGES)
    placements = [d.placement for page in doc for d in decode_font_diagrams(page)]
    assert len(placements) == 7
    assert placements[0] == AFTER_7_F3


@needs_workbook
def test_real_nic_diagrams_with_side_markers():
    doc = fitz.open(WORKBOOK)
    found = [(d.placement, d.turn) for d in decode_font_diagrams(doc[18])]
    assert found == [
        ("r2k4/8/8/8/8/8/2K4R/8", "w"),
        (ROOK_ENDING, "b"),
        ("4r3/8/1p4PK/1P6/pP2k3/P2p4/8/7R", "w"),
    ]
