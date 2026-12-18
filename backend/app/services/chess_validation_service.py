from __future__ import annotations

from typing import Optional

import chess

OCR_CONFUSIONS: dict[str, str] = {
    "0": "O",
    "1": "I",
    "l": "1",
    "3": "B",
    "8": "B",
    "5": "S",
    "A": "4",
    "I": "1",
    "S": "5",
    "Z": "2",
    "z": "2",
    "6": "b",
}

def _levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        curr = [i]
        for j, cb in enumerate(b, start=1):
            ins = curr[j - 1] + 1
            delete = prev[j] + 1
            sub = prev[j - 1] + (ca != cb)
            curr.append(min(ins, delete, sub))
        prev = curr
    return prev[-1]


def _ocr_variants(san: str) -> list[str]:
    variants: set[str] = {san}

    for bad, good in OCR_CONFUSIONS.items():
        if bad in san:
            variants.add(san.replace(bad, good))

    replaced = "".join(OCR_CONFUSIONS.get(ch, ch) for ch in san)
    variants.add(replaced)

    for i, ch in enumerate(san):
        if ch in OCR_CONFUSIONS:
            variants.add(san[:i] + OCR_CONFUSIONS[ch] + san[i + 1 :])

    return list(variants)


def _try_parse(board: chess.Board, san: str) -> Optional[chess.Move]:
    try:
        return board.parse_san(san)
    except (ValueError, chess.InvalidMoveError, chess.IllegalMoveError, chess.AmbiguousMoveError):
        return None


def _legal_sans(board: chess.Board) -> list[str]:
    return [board.san(move) for move in board.legal_moves]


def _resolve_move(board: chess.Board, raw_san: str) -> tuple[Optional[chess.Move], Optional[str], bool]:
    text = (raw_san or "").strip()
    if not text:
        return None, None, False

    move = _try_parse(board, text)
    if move is not None:
        canonical = board.san(move)
        repaired = text.rstrip("+#!?") != canonical.rstrip("+#!?")
        return move, canonical, repaired

    for variant in _ocr_variants(text):
        if variant == text:
            continue
        move = _try_parse(board, variant)
        if move is not None:
            return move, board.san(move), True

    legal = _legal_sans(board)
    probes = {text, *_ocr_variants(text)}
    matches: dict[str, int] = {}
    for candidate in legal:
        best = min(_levenshtein(probe, candidate) for probe in probes)
        if best <= 1:
            matches[candidate] = best

    if not matches:
        return None, None, False

    best_distance = min(matches.values())
    winners = [san for san, dist in matches.items() if dist == best_distance]
    if len(winners) != 1:
        return None, None, False

    winner = winners[0]
    move = _try_parse(board, winner)
    if move is None:
        return None, None, False
    return move, board.san(move), True


def repair_move(board: chess.Board, raw_san: str) -> tuple[Optional[chess.Move], Optional[str]]:
    text = (raw_san or "").strip()
    if not text or _try_parse(board, text) is not None:
        return None, None
    move, canonical, _ = _resolve_move(board, text)
    if move is None or canonical is None:
        return None, None
    printed = {_piece_letter(probe) for probe in (text, *_ocr_variants(text))}
    if _piece_letter(canonical) not in printed:
        return None, None
    return move, canonical


def repair_candidates(board: chess.Board, raw_san: str) -> list[tuple[chess.Move, str]]:
    text = (raw_san or "").strip().rstrip("+#")
    if not text or _try_parse(board, text) is not None:
        return []
    probes = {text, *(v.rstrip("+#") for v in _ocr_variants(text))}
    found: list[tuple[chess.Move, str]] = []
    for move in board.legal_moves:
        san = board.san(move)
        if min(_levenshtein(probe, san.rstrip("+#")) for probe in probes) <= 1:
            found.append((move, san))
    return found


def _piece_letter(san: str) -> str:
    head = san.strip()[:1]
    if head in "KQRBN":
        return head
    return "O" if head in "O0" else "P"


def board_from_placement(
    placement: str,
    turn: chess.Color = chess.WHITE,
    fullmove_number: int = 1,
) -> Optional[chess.Board]:
    board = chess.Board(None)
    try:
        board.set_board_fen(placement.strip().split()[0])
    except ValueError:
        return None
    board.turn = turn
    board.fullmove_number = max(1, int(fullmove_number or 1))
    board.set_castling_fen("KQkq")
    board.castling_rights = board.clean_castling_rights()

    fatal = (
        chess.STATUS_NO_WHITE_KING
        | chess.STATUS_NO_BLACK_KING
        | chess.STATUS_TOO_MANY_KINGS
        | chess.STATUS_PAWNS_ON_BACKRANK
        | chess.STATUS_OPPOSITE_CHECK
    )
    if board.status() & fatal:
        return None
    return board
