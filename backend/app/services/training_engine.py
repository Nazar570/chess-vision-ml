import asyncio
from collections.abc import Callable
from contextlib import asynccontextmanager
import os
from pathlib import Path
import shutil
from typing import Literal

import chess
import chess.engine


HintProfile = Literal["quick", "deep"]
LEVEL_NAMES = ("Łatwy", "Średnio łatwy", "Średni", "Mocny", "Bardzo mocny")
HINT_SECONDS = {"quick": 0.25, "deep": 1.5}
ANALYSIS_SECONDS = 10.0
ANALYSIS_MOVETIME = 9.5
SEARCH_DEPTH = 24
MOVE_SECONDS = (0.35, 0.60, 0.80, 7.5, 9.5)
FULL_STRENGTH = {"UCI_LimitStrength": False, "Skill Level": 20}
UCI_TIMEOUT = 4.0
LOCAL_STOCKFISH = (
    Path(__file__).resolve().parents[2] / "models" / "stockfish-19" / "stockfish-linux-x86-64-universal"
)
_JOB = asyncio.Lock()
_analysis_task: asyncio.Task | None = None


class EngineUnavailable(Exception):
    pass


class AnalysisInterrupted(EngineUnavailable):
    pass


def executable() -> str:
    configured = os.getenv("STOCKFISH_PATH")
    candidates = (configured,) if configured else (
        str(LOCAL_STOCKFISH), shutil.which("stockfish"), "/usr/games/stockfish",
    )
    for item in candidates:
        if item:
            path = Path(item).expanduser().resolve()
            if path.is_file() and os.access(path, os.X_OK):
                return str(path)
    raise EngineUnavailable("Stockfish jest niedostępny. Sprawdź instalację lub STOCKFISH_PATH.")


@asynccontextmanager
async def uci_engine(*, analysis: bool = False):
    global _analysis_task
    if analysis and _JOB.locked():
        raise AnalysisInterrupted("Stockfish jest zajęty.")
    try:
        async with asyncio.timeout(2):
            await _JOB.acquire()
    except TimeoutError as exc:
        raise EngineUnavailable("Stockfish jest zajęty. Ponów próbę.") from exc
    if analysis:
        _analysis_task = asyncio.current_task()
    transport = None
    engine = None
    try:
        async with asyncio.timeout(UCI_TIMEOUT):
            transport, engine = await chess.engine.UciProtocol.popen([executable()])
            await engine.initialize()
            if "stockfish" not in engine.id.get("name", "").lower():
                raise EngineUnavailable("Skonfigurowany program nie zgłasza się jako Stockfish.")
            await engine.configure({"Threads": 1, "Hash": 16})
            await engine.ping()
        yield engine
    except TimeoutError as exc:
        raise EngineUnavailable("Stockfish przekroczył limit czasu. Ponów próbę.") from exc
    except (OSError, chess.engine.EngineError) as exc:
        raise EngineUnavailable("Nie udało się wykonać zadania w Stockfishu. Ponów próbę.") from exc
    finally:
        if analysis:
            _analysis_task = None
        try:
            if transport is not None:
                transport.close()
                await asyncio.wait_for(asyncio.shield(engine.returncode), timeout=2)
        except TimeoutError as exc:
            raise EngineUnavailable("Stockfish nie zakończył pracy w wyznaczonym czasie.") from exc
        finally:
            _JOB.release()


def levels(engine: chess.engine.UciProtocol) -> list[dict]:
    elo = engine.options.get("UCI_Elo")
    limit_strength = engine.options.get("UCI_LimitStrength")
    if (elo is None or elo.min is None or elo.max is None or elo.max - elo.min < 4
            or limit_strength is None or limit_strength.type != "check"):
        raise EngineUnavailable("Ta wersja Stockfisha nie obsługuje pięciu poziomów UCI Elo.")
    return [
        {
            "id": i,
            "label": name,
            "elo": None if i == len(LEVEL_NAMES) - 1 else elo.min + round(i * (elo.max - elo.min) / 4),
        }
        for i, name in enumerate(LEVEL_NAMES)
    ]


async def capabilities() -> dict:
    async with uci_engine() as engine:
        return {"name": engine.id["name"], "levels": levels(engine)}


async def analyse_moves(board: chess.Board, profile: HintProfile) -> list[str]:
    seconds = HINT_SECONDS[profile]
    async with uci_engine(analysis=True) as engine:
        async with asyncio.timeout(UCI_TIMEOUT + seconds):
            lines = await engine.analyse(
                board, chess.engine.Limit(time=seconds), multipv=3,
                options=FULL_STRENGTH,
            )
        return [
            line["pv"][0].uci() for line in lines
            if line.get("pv") and line["pv"][0] in board.legal_moves
        ]


async def stream_analysis(board: chess.Board, publish: Callable[[dict], None]) -> None:
    legal = set(board.legal_moves)
    depth = 0
    moves: dict[int, str] = {}
    score = None
    async with uci_engine(analysis=True) as engine:
        async with asyncio.timeout(ANALYSIS_SECONDS):
            with await engine.analysis(
                board, chess.engine.Limit(time=ANALYSIS_MOVETIME, depth=SEARCH_DEPTH), multipv=3,
                options=FULL_STRENGTH,
            ) as analysis:
                async for info in analysis:
                    pv = info.get("pv")
                    line_depth = info.get("depth", 0)
                    if not pv or pv[0] not in legal or line_depth < depth or not line_depth:
                        continue
                    rank = info.get("multipv", 1)
                    if rank == 1:
                        if "score" not in info:
                            continue
                        white = info["score"].white()
                        score = {"cp": white.score(), "mate": white.mate()}
                        depth = line_depth
                        moves = {1: pv[0].uci()}
                    elif line_depth == depth and moves:
                        moves[rank] = pv[0].uci()
                    else:
                        continue
                    publish({"depth": depth, "score": score, "moves": [moves[i] for i in sorted(moves)]})
    if not moves:
        raise EngineUnavailable("Stockfish nie zwrócił legalnej sugestii.")


async def choose_move(board: chess.Board, level: int, hint: HintProfile | None) -> chess.Move:
    if _analysis_task is not None and not _analysis_task.cancelling():
        _analysis_task.cancel()
    async with uci_engine() as engine:
        seconds = HINT_SECONDS[hint] if hint else MOVE_SECONDS[level]
        elo = None if hint else levels(engine)[level]["elo"]
        options = FULL_STRENGTH if elo is None else {"UCI_LimitStrength": True, "UCI_Elo": elo}
        limit = chess.engine.Limit(time=seconds, depth=None if hint else SEARCH_DEPTH)

        async with asyncio.timeout(UCI_TIMEOUT + seconds):
            result = await engine.play(board, limit, options=options)
        if result.move not in board.legal_moves:
            raise EngineUnavailable("Stockfish zwrócił nielegalny ruch. Ponów próbę.")
        return result.move
