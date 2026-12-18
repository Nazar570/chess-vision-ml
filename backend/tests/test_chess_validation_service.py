import chess

from app.services.chess_validation_service import repair_candidates, repair_move


def _after(*sans: str) -> chess.Board:
    board = chess.Board()
    for san in sans:
        board.push_san(san)
    return board


def test_repair_leaves_a_legal_move_alone():
    assert repair_move(chess.Board(), "e4") == (None, None)


def test_repair_fixes_a_bishop_printed_as_three():
    board = _after("e4", "e5")
    move, san = repair_move(board, "3c4")
    assert san == "Bc4"
    assert move == board.parse_san("Bc4")


def test_repair_fixes_a_doubled_letter():
    board = _after("e4", "e5")
    move, san = repair_move(board, "Nff3")
    assert san == "Nf3"
    assert move == board.parse_san("Nf3")


def test_repair_refuses_an_ambiguous_move():
    board = _after("e4", "e5")
    assert repair_move(board, "N3") == (None, None)
    assert {san for _, san in repair_candidates(board, "N3")} >= {"Nf3", "Nc3"}
