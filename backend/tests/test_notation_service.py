import chess
import pytest

from app.services.notation_service import (
    MarkToken,
    MoveToken,
    is_figurine_font,
    normalize_glyphs,
    normalize_notation,
    parse_lan,
    tokenize,
)
RAW_OPENING = "1.e4 c5 2.¤f3 d6 3.d4 cxd4 4.¤xd4 ¤f6 5.¤c3 a6 6.¥e3 e6 7.f3 ¥e7 8.£d2 b5 9.g4 ¥b7 10.0–0–0 0–0"
CLEAN_OPENING = "1.e4 c5 2.Nf3 d6 3.d4 cxd4 4.Nxd4 Nf6 5.Nc3 a6 6.Be3 e6 7.f3 Be7 8.Qd2 b5 9.g4 Bb7 10.O-O-O O-O"


def moves(text, bold=None):
    return [t for t in tokenize(text, bold) if isinstance(t, MoveToken)]


def sans(text):
    return [t.san for t in moves(text)]


def test_figurine_glyphs_become_piece_letters():
    assert normalize_notation(RAW_OPENING) == CLEAN_OPENING


def test_cleaned_opening_is_playable():
    board = chess.Board()
    for tok in moves(normalize_notation(RAW_OPENING)):
        board.push_san(tok.san)
    assert board.fen().startswith("rn1q1rk1/1b2bppp/p2ppn2/1p6/3NP1P1/2N1BP2/PPPQ3P/2KR1B1R w")


def test_unicode_chess_symbols_and_check_marks():
    assert normalize_notation("♔e2 ♕d1 ♖a1 ♗c4 ♘f3 ♚e7 ♛d8 ♜a8 ♝c5 ♞f6") == "Ke2 Qd1 Ra1 Bc4 Nf3 Ke7 Qd8 Ra8 Bc5 Nf6"
    assert normalize_notation("¥xe6† ¢h8") == "Bxe6+ Kh8"


def test_currency_signs_are_only_pieces_in_move_context():
    assert normalize_notation("It cost £5, then £d2") == "It cost £5, then Qd2"
    assert normalize_glyphs("£", figurine_font=True) == "Q"
    assert is_figurine_font("SPAriesFig-Bold") and is_figurine_font("SPTimeFig-Roman")
    assert not is_figurine_font("TimesNewRoman-Bold")


def test_castling_spellings_are_unified():
    assert sans("10.0-0-0 0-0 11.O–O o-o-o") == ["O-O-O", "O-O", "O-O", "O-O-O"]
    assert sans("10.0- 0-0 O - O 11.Rd1") == ["O-O-O", "O-O", "Rd1"]


def test_numbers_colours_and_suffixes():
    toks = moves("14...Ne5 15.Nd4! Bb7 16.h5?! Rc8 17.Qxd7+ Kh8 18.e8=Q# 1-0")
    assert [(t.san, t.number, t.color) for t in toks] == [
        ("Ne5", 14, "b"), ("Nd4", 15, "w"), ("Bb7", None, None), ("h5", 16, "w"),
        ("Rc8", None, None), ("Qxd7", 17, "w"), ("Kh8", None, None), ("e8=Q", 18, "w"),
    ]
    assert [t.suffix for t in toks][1] == "!" and [t.suffix for t in toks][3] == "?!"
    assert toks[5].check == "+" and toks[7].check == "#"
    assert toks[0].text == "14...Ne5" and toks[1].text == "15.Nd4!"


def test_spaced_and_ellipsis_move_numbers():
    assert [(t.san, t.number, t.color) for t in moves("1. e4 e5 2. Nf3 2… Nc6 3 ... a6")] == [
        ("e4", 1, "w"), ("e5", None, None), ("Nf3", 2, "w"), ("Nc6", 2, "b"), ("a6", 3, "b"),
    ]


def test_marks_for_brackets_and_results():
    toks = tokenize("15.Nd4 (15.h5 dxe4) 15...Bb7 ½-½")
    kinds = [t.kind for t in toks if isinstance(t, MarkToken)]
    assert kinds == ["open", "close", "result"]
    assert [t.value for t in toks if isinstance(t, MarkToken) and t.kind == "result"] == ["½-½"]


def test_list_labels_are_not_brackets():
    toks = tokenize("a) 23...Bc8 24.Rxe7 b) 23...Bc5")
    assert [t.kind for t in toks if isinstance(t, MarkToken)] == []
    assert [t.san for t in toks if isinstance(t, MoveToken)] == ["Bc8", "Rxe7", "Bc5"]


def test_prose_is_not_mistaken_for_moves():
    text = "In 1987 Short won 3 games; see page 12. A pawn on e4 or the c4-square matters, Be careful."
    assert [t for t in moves(text) if t.numbered] == []


def test_bold_flag_follows_the_characters():
    text = "13.g5 Nd7 Even the crude: 14.h5"
    bold = [i < 9 for i in range(len(text))]
    assert [(t.san, t.bold) for t in moves(text, bold)] == [("g5", True), ("Nd7", True), ("h5", False)]


def test_long_algebraic_is_understood():
    assert parse_lan("e2-e4") is not None and parse_lan("Ng1-f3") is not None and parse_lan("Nf3") is None
    assert [parse_lan(t.san) is not None for t in moves("1.e2-e4 e7-e5 2.Nf3")] == [True, True, False]
