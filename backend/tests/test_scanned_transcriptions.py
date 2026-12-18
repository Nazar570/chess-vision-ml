import json

import chess
import pytest

from app.services.book_layout_service import Paragraph, elements_from_markup
from app.services.game_tree_service import build_games
from app.services.pipeline_service import _transcription_problem
from tests.helpers import FIXTURES


@pytest.fixture(scope="module")
def transcriptions():
    return json.loads((FIXTURES / "scanned_pages_transcriptions.json").read_text(encoding="utf-8"))


def boards_of(page):
    return [(tuple(bbox), placement, confidence) for bbox, placement, confidence in page["boards"]]


def problems(pages):
    return [
        _transcription_problem(p["markup"], boards_of(p), "", p["width"], p["height"]) for p in pages
    ]


def test_faithful_transcription_passes_the_page_checks(transcriptions):
    assert problems(transcriptions["gemini"]["pages"]) == [None, None, None]


def test_invented_transcription_is_caught_on_every_page(transcriptions):
    pages = transcriptions["ollama"]["pages"]
    assert "Sicilian Defense" in pages[0]["markup"]
    found = problems(pages)

    assert all(found), found
    assert "diagrams it locates" in found[0] and "15 diagrams where the page has 4" in found[1]


@pytest.fixture(scope="module")
def scanned_games(transcriptions):
    elements = []
    for page_no, page in enumerate(transcriptions["gemini"]["pages"], 1):
        elements += elements_from_markup(
            page["markup"], page_no, boards_of(page), page["width"], 10.0, page["height"]
        )
    return elements, build_games(elements, body_size=10.0)


def test_each_exercise_gets_its_own_board_number_and_side_to_move(scanned_games):
    _elements, result = scanned_games
    by_title = {g.title: g for g in result.games}

    assert sorted(by_title, key=lambda t: int(t.split()[1])) == [f"Position {n}" for n in range(1, 11)]
    assert by_title["Position 2"].root.board.board_fen() == "4k3/1p3pp1/p3b2p/8/8/5PN1/PPP3P1/3K4"
    assert by_title["Position 8"].root.board.board_fen() == "r1b2rk1/3p1ppp/p1p1p3/4q3/1bP1P1n1/2NB4/PPQB1PPP/R3K2R"
    assert by_title["Position 9"].root.board.board_fen() == "5K1k/R7/8/8/2r5/8/p7/8"
    assert by_title["Position 10"].root.board.board_fen() == "5r1k/p1nR3p/qp3bp1/2p5/5Q2/8/P4PPP/1R4K1"
    for number in (2, 5, 9, 10):
        game = by_title[f"Position {number}"]
        assert game.turn_known and game.root.board.turn == chess.BLACK
    for number in (1, 3, 4, 6, 7, 8):
        assert by_title[f"Position {number}"].turn_known is False


def test_move_printed_in_a_caption_is_played_from_that_diagram(scanned_games):
    _elements, result = scanned_games
    game = next(g for g in result.games if g.title == "Position 5")

    assert game.kind == "fragment"
    assert game.root.board.fen().startswith("rn1q1rk1/p2bbppp/4pn2/2ppN1B1/8/2NBPQ2/PPP2PPP/R4RK1 b")
    assert [n.label for n in game.main_line] == ["1...c4"]
    assert game.main_line[0].comment == "Do you agree?"
    assert not any(g.unresolved for g in result.games) and not result.orphan_moves


def test_every_transcribed_paragraph_is_shown_exactly_once(scanned_games):
    elements, result = scanned_games
    headings = {"Month 1", "No. 1 - 30", "Month I"}
    printed = sorted(el.text for el in elements if isinstance(el, Paragraph) and el.text not in headings)
    shown = sorted(
        block.paragraph.text for game in result.games for block in game.blocks if block.paragraph is not None
    )
    assert shown == printed
    assert {g.subtitle for g in result.games if g.subtitle} == {"No. 1 - 30", "Month I"}

    caption = "White\u2019s last move Ke2\u2013d1 ignored that the pawn on a2 is not protected."
    holders = [
        g.title for g in result.games
        if any(b.paragraph is not None and b.paragraph.text.startswith(caption) for b in g.blocks)
    ]
    assert holders == ["Position 2"]
