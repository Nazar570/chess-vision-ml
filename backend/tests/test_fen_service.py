from app.services.fen_service import build_fen_from_predictions


def test_build_fen():
    preds = ['r', 'n', 'b', 'q', 'k', 'b', 'n', 'r'] + ['empty'] * 48 + ['R', 'N', 'B', 'Q', 'K', 'B', 'N', 'R']
    fen = build_fen_from_predictions(preds)
    assert isinstance(fen, str)
    assert "/" in fen
