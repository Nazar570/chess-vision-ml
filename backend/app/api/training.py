import asyncio
from contextlib import aclosing
import json
from typing import Annotated, Literal

import chess
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, StringConstraints
from starlette.types import Send

from app.services import training_engine


router = APIRouter(prefix="/api/training", tags=["training"])
Fen = Annotated[str, StringConstraints(max_length=128)]
Uci = Annotated[str, StringConstraints(pattern=r"^[a-h][1-8][a-h][1-8][qrbn]?$")]

RESULTS = {
    chess.Termination.CHECKMATE: "Mat",
    chess.Termination.STALEMATE: "Pat",
    chess.Termination.INSUFFICIENT_MATERIAL: "Niewystarczający materiał",
    chess.Termination.SEVENTYFIVE_MOVES: "Reguła 75 posunięć",
    chess.Termination.FIVEFOLD_REPETITION: "Pięciokrotne powtórzenie pozycji",
    chess.Termination.FIFTY_MOVES: "Reguła 50 posunięć",
    chess.Termination.THREEFOLD_REPETITION: "Trzykrotne powtórzenie pozycji",
}


class BookHistory(BaseModel):
    root: Fen
    moves: list[Uci] = Field(max_length=2048)


class FenPosition(BaseModel):
    fen: Fen


class TrainingPosition(FenPosition):
    turn: Literal["w", "b"] | None = None
    history: BookHistory | None = None
    moves: list[Uci] = Field(default_factory=list, max_length=2048)


class PositionAction(TrainingPosition):
    move: Uci | None = None
    claim: bool = False


class EngineAction(TrainingPosition):
    level: int = Field(ge=0, le=4)
    hint: training_engine.HintProfile | None = None


class AnalysisStreamAction(TrainingPosition):
    client: Annotated[str, StringConstraints(min_length=1, max_length=64)] | None = None
    version: int = Field(default=0, ge=0)


class AnalysisAction(AnalysisStreamAction):
    profile: training_engine.HintProfile


_client_analysis: dict[str, tuple[int, asyncio.Task]] = {}


def read_fen(fen: str) -> chess.Board:
    if len(fen.split()) != 6:
        raise ValueError("Pozycja nie zawiera sześciu pól FEN.")
    board = chess.Board(fen)
    status = board.status()
    if status & (chess.STATUS_NO_WHITE_KING | chess.STATUS_NO_BLACK_KING | chess.STATUS_TOO_MANY_KINGS):
        raise ValueError("Na planszy musi być po jednym królu każdego koloru.")
    if status & chess.STATUS_BAD_CASTLING_RIGHTS:
        raise ValueError("Prawa do roszady są sprzeczne z ustawieniem figur.")
    if status & chess.STATUS_INVALID_EP_SQUARE:
        raise ValueError("Pole bicia w przelocie jest nieprawidłowe.")
    if status:
        raise ValueError("Ustawienie figur lub wskazana strona na ruchu są nieprawidłowe.")
    return board


def starting_board(position: TrainingPosition) -> chess.Board:
    fen = position.fen.split()
    if position.turn is not None and len(fen) == 6:
        fen[1] = position.turn
    try:
        target = read_fen(" ".join(fen))
    except ValueError as exc:
        raise HTTPException(422, f"Nie można rozpocząć gry. Nieprawidłowa pozycja FEN. {exc}") from exc

    if position.history and position.turn is None:
        try:
            board = read_fen(position.history.root)
            for uci in position.history.moves:
                board.push_uci(uci)
            exact = board.fen(en_passant="fen") == target.fen(en_passant="fen")
            omitted_ep = target.ep_square is None and board.fen() == target.fen()
            if exact or omitted_ep:
                board.ep_square = target.ep_square
                return board
        except ValueError:
            pass
    return target


def add_move(board: chess.Board, uci: str) -> dict:
    if board.outcome() is not None:
        raise HTTPException(409, "Partia jest zakończona.")
    try:
        move = board.parse_uci(uci)
    except ValueError as exc:
        raise HTTPException(422, "Ten ruch jest nielegalny w bieżącej pozycji.") from exc
    number, color = board.fullmove_number, "w" if board.turn else "b"
    san = board.san_and_push(move)
    return {"uci": uci, "san": san, "number": number, "color": color}


def replay(position: TrainingPosition) -> tuple[chess.Board, list[dict]]:
    board = starting_board(position)
    return board, [add_move(board, uci) for uci in position.moves]


def snapshot(board: chess.Board, moves: list[dict], claim: bool = False) -> dict:
    end = board.outcome()
    claimable = None
    if end is None:
        claimable = board.outcome(claim_draw=True)
        if claim and claimable is None:
            raise HTTPException(409, "W tej pozycji nie ma podstawy do zgłoszenia remisu.")
    elif claim:
        raise HTTPException(409, "Partia jest zakończona.")
    if claim:
        end = claimable
    return {
        "fen": board.fen(en_passant="fen"),
        "turn": "w" if board.turn else "b",
        "check": board.is_check(),
        "legal": [] if end else [move.uci() for move in board.legal_moves],
        "moves": moves,
        "claim": RESULTS[claimable.termination] if claimable and not end else None,
        "outcome": (
            {"result": end.result(), "reason": RESULTS[end.termination], "claimed": claim}
            if end else None
        ),
    }


@router.get("/engine")
async def engine_info():
    try:
        return await training_engine.capabilities()
    except training_engine.EngineUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc


@router.post("/position")
def position_action(action: PositionAction):
    if action.move and action.claim:
        raise HTTPException(422, "Wybierz ruch albo zgłoszenie remisu.")
    board, moves = replay(action)
    if action.move:
        moves.append(add_move(board, action.move))
    return snapshot(board, moves, action.claim)


@router.post("/book-legal")
def book_legal(position: FenPosition):
    board = starting_board(TrainingPosition(fen=position.fen))
    return {"legal": [move.uci() for move in board.legal_moves]}


@router.post("/engine")
async def engine_action(action: EngineAction, request: Request):
    board, moves = replay(action)
    if board.outcome():
        raise HTTPException(409, "Partia jest zakończona.")
    job = asyncio.create_task(training_engine.choose_move(board, action.level, action.hint))
    try:
        if not await connected_result(request, job):
            return {"interrupted": True}
        move = job.result()
    except training_engine.EngineUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    if action.hint:
        return {"uci": move.uci(), "san": board.san(move)}
    moves.append(add_move(board, move.uci()))
    return snapshot(board, moves)


async def wait_for_disconnect(request: Request):
    while (await request.receive())["type"] != "http.disconnect":
        pass


async def connected_result(request: Request, job: asyncio.Task) -> bool:
    disconnect = asyncio.create_task(wait_for_disconnect(request))
    try:
        done, _ = await asyncio.wait((job, disconnect), return_when=asyncio.FIRST_COMPLETED)
        return job in done and not job.cancelled()
    finally:
        for task in (job, disconnect):
            if not task.done() and not task.cancelling():
                task.cancel()
        await asyncio.gather(job, disconnect, return_exceptions=True)


def superseded(action: AnalysisStreamAction) -> bool:
    previous = _client_analysis.get(action.client) if action.client else None
    if previous:
        version, task = previous
        if action.version <= version:
            return True
        if not task.done() and not task.cancelling():
            task.cancel()
    return False


@router.post("/analysis")
async def analysis_action(action: AnalysisAction, request: Request):
    if superseded(action):
        return {"moves": [], "interrupted": True}
    board, _ = replay(action)
    if board.outcome():
        return {"moves": []}

    job = asyncio.create_task(training_engine.analyse_moves(board, action.profile))
    if action.client:
        _client_analysis[action.client] = (action.version, job)
    try:
        if not await connected_result(request, job):
            return {"moves": [], "interrupted": True}
        return {"moves": job.result()}
    except training_engine.AnalysisInterrupted:
        return {"moves": [], "interrupted": True}
    except training_engine.EngineUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    finally:
        if action.client and _client_analysis.get(action.client) == (action.version, job):
            del _client_analysis[action.client]


class AnalysisStream(StreamingResponse):
    async def stream_response(self, send: Send) -> None:
        async with aclosing(self.body_iterator):
            await super().stream_response(send)


@router.post("/analysis/stream")
async def analysis_stream(action: AnalysisStreamAction):
    board, _ = replay(action)

    async def events():
        if superseded(action):
            yield '{"interrupted":true}\n'
            return
        if board.outcome():
            return

        updates: asyncio.Queue[dict | None] = asyncio.Queue()

        def finish(task: asyncio.Task) -> None:
            if not task.cancelled():
                task.exception()
            updates.put_nowait(None)

        job = asyncio.create_task(training_engine.stream_analysis(board, updates.put_nowait))
        job.add_done_callback(finish)
        if action.client:
            _client_analysis[action.client] = (action.version, job)
        try:
            while (update := await updates.get()) is not None:
                if job.cancelled() or job.cancelling():
                    break
                yield json.dumps(update) + "\n"
            if job.cancelled() or job.cancelling():
                yield '{"interrupted":true}\n'
            else:
                job.result()
        except training_engine.AnalysisInterrupted:
            yield '{"interrupted":true}\n'
        except training_engine.EngineUnavailable as exc:
            yield json.dumps({"error": str(exc)}) + "\n"
        finally:
            if action.client and _client_analysis.get(action.client) == (action.version, job):
                del _client_analysis[action.client]
            if not job.done() and not job.cancelling():
                job.cancel()

    return AnalysisStream(events(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store"})
