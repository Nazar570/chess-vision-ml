import asyncio
import json
from types import SimpleNamespace

import chess
import chess.engine
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import training_engine


client = TestClient(app)
PREFIX = "/api/training"
INITIAL = chess.STARTING_FEN


def position(fen=INITIAL, **actions):
    return client.post(PREFIX + "/position", json={"fen": fen, **actions})


def test_invalid_and_illegal_start_keep_the_source_fen():
    assert "królu" in position("8/8/8/8/8/8/8/8 w - - 0 1").json()["detail"]
    assert position(move="e2e5").status_code == 422
    assert position().json()["fen"] == INITIAL
    assert position(turn="b").json()["turn"] == "b"


def test_full_fen_en_passant_castling_and_counters():
    fen = "r3k2r/8/8/3pP3/8/8/8/R3K2R w KQkq d6 21 37"
    state = position(fen).json()
    assert state["fen"] == fen
    assert {"e5d6", "e1g1", "e1c1"}.issubset(state["legal"])
    assert position(fen, move="e1g1").json()["fen"] == "r3k2r/8/8/3pP3/8/8/8/R4RK1 b kq - 22 37"
    assert position(fen, move="e5d6").json()["moves"][0] == {
        "uci": "e5d6", "san": "exd6", "number": 37, "color": "w",
    }


@pytest.mark.parametrize("piece", "qrbn")
def test_every_promotion(piece):
    fen = "7k/P7/8/8/8/8/8/7K w - - 0 1"
    assert position(fen, move="a7a8").status_code == 422
    assert position(fen, move="a7a8" + piece).json()["moves"][0]["san"].startswith(f"a8={piece.upper()}")


@pytest.mark.parametrize(("fen", "reason"), [
    ("7k/6Q1/6K1/8/8/8/8/8 b - - 0 1", "Mat"),
    ("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1", "Pat"),
    ("7k/8/8/8/8/8/8/K7 b - - 0 1", "Niewystarczający materiał"),
    ("7k/8/8/8/8/8/R7/K7 w - - 150 77", "Reguła 75 posunięć"),
])


def test_automatic_end(fen, reason):
    state = position(fen).json()
    assert state["outcome"]["reason"] == reason
    assert state["outcome"]["claimed"] is False
    assert state["legal"] == []
    assert position(fen, move="h8g8").status_code == 409


def test_book_legal_moves_follow_the_position_without_game_adjudication():
    fen = "7k/8/8/8/8/8/R7/K7 w - - 150 77"
    response = client.post(PREFIX + "/book-legal", json={"fen": fen})
    assert response.status_code == 200
    assert "a2h2" in response.json()["legal"]
    assert position(fen).json()["legal"] == []


def test_source_history_repetition_and_draw_claims():
    cycle = ["g1f3", "g8f6", "f3g1", "f6g8"]
    board = chess.Board()
    for uci in cycle * 2:
        board.push_uci(uci)
    fen = board.fen()
    history = {"root": INITIAL, "moves": cycle * 2}
    assert position(fen).json()["claim"] is None
    assert position(fen, history={"root": INITIAL, "moves": ["g1f3"]}).json()["claim"] is None
    assert position(fen, history=history).json()["claim"] == "Trzykrotne powtórzenie pozycji"
    assert position(fen, history=history, claim=True).json()["outcome"] == {
        "reason": "Trzykrotne powtórzenie pozycji", "result": "1/2-1/2", "claimed": True,
    }
    automatic = position(fen, history=history, moves=cycle * 2).json()["outcome"]
    assert automatic["reason"] == "Pięciokrotne powtórzenie pozycji"
    assert automatic["claimed"] is False
    assert position("7k/8/8/8/8/8/R7/K7 w - - 100 52").json()["claim"] == "Reguła 50 posunięć"


@pytest.fixture
def uci_stub(monkeypatch, tmp_path):
    opened = []

    async def popen(command):
        engine = SimpleNamespace(
            id={"name": "Stockfish test"},
            options={
                "UCI_Elo": chess.engine.Option("UCI_Elo", "spin", 1320, 1320, 3190, None),
                "UCI_LimitStrength": chess.engine.Option("UCI_LimitStrength", "check", False, None, None, None),
            },
            returncode=asyncio.get_running_loop().create_future(),
            command=command,
            events=[],
        )
        opened.append(engine)

        async def initialize():
            engine.events.append("uci")

        async def ping():
            engine.events.append("isready")

        async def configure(options):
            engine.events.append(options)

        async def play(board, limit, options):
            engine.events.append((board.fen(en_passant="fen"), limit.time, limit.depth, options))
            if outcome == "timeout":
                raise TimeoutError
            if outcome == "failure":
                raise chess.engine.EngineTerminatedError("engine failed")
            if outcome == "illegal":
                return SimpleNamespace(move=chess.Move.from_uci("a1a8"))
            return SimpleNamespace(move=next(iter(board.legal_moves)))

        async def analyse(board, limit, multipv, options):
            engine.events.append((board.fen(en_passant="fen"), limit.time, multipv, options))
            return [{"pv": [move]} for move in list(board.legal_moves)[:multipv]]

        async def analysis(board, limit, multipv, options):
            engine.events.append((board.fen(en_passant="fen"), limit.time, limit.depth, multipv, options))
            first, alternative, next_best = list(board.legal_moves)[:3]
            result = chess.engine.AnalysisResult()
            score = chess.engine.PovScore(chess.engine.Cp(42), board.turn)
            result.post({"depth": 1, "pv": [chess.Move.from_uci("a1a8")], "score": score})
            result.post({"depth": 2, "multipv": 1, "pv": [first], "score": score})
            result.post({"depth": 2, "multipv": 2, "pv": [alternative], "score": score})
            result.post({
                "depth": 7, "multipv": 1, "pv": [next_best],
                "score": chess.engine.PovScore(chess.engine.Mate(3), board.turn),
            })
            result.set_finished(chess.engine.BestMove(next_best, None))
            return result

        def close():
            engine.events.append("closed")
            engine.returncode.set_result(0)

        engine.initialize = initialize
        engine.ping = ping
        engine.configure = configure
        engine.play = play
        engine.analyse = analyse
        engine.analysis = analysis
        return SimpleNamespace(close=close), engine

    def select_outcome(value):
        nonlocal outcome
        outcome = value

    outcome = "ok"
    binary = tmp_path / "fake stockfish"
    binary.touch(mode=0o700)
    monkeypatch.setenv("STOCKFISH_PATH", str(binary))
    monkeypatch.setattr(chess.engine.UciProtocol, "popen", popen)
    return opened, select_outcome


def test_engine_levels_move_and_hint_are_isolated(uci_stub):
    opened, _ = uci_stub
    levels = client.get(PREFIX + "/engine").json()["levels"]
    assert [level["elo"] for level in levels] == [1320, 1788, 2255, 2722, None]

    for level, seconds in enumerate((0.35, 0.60, 0.80, 7.5, 9.5)):
        game = client.post(PREFIX + "/engine", json={"fen": INITIAL, "level": level}).json()
        assert len(game["moves"]) == 1
        assert game["turn"] == "b"
        options = (
            {"UCI_LimitStrength": False, "Skill Level": 20} if level == 4
            else {"UCI_LimitStrength": True, "UCI_Elo": levels[level]["elo"]}
        )
        assert opened[-1].events[-2] == (INITIAL, seconds, 24, options)

    for profile, seconds in (("quick", 0.25), ("deep", 1.5)):
        hint = client.post(PREFIX + "/engine", json={"fen": INITIAL, "level": 0, "hint": profile}).json()
        assert set(hint) == {"uci", "san"}
        assert hint["uci"] in position().json()["legal"]
        assert opened[-1].events[-2] == (INITIAL, seconds, None, {"UCI_LimitStrength": False, "Skill Level": 20})

    for engine in opened:
        assert len(engine.command) == 1
        assert engine.events[:3] == ["uci", {"Threads": 1, "Hash": 16}, "isready"]
        assert engine.events[-1] == "closed"


def test_analysis_returns_ranked_legal_moves_without_playing_them(uci_stub):
    opened, _ = uci_stub
    board = chess.Board()
    board.push_uci("e2e4")
    response = client.post(PREFIX + "/analysis", json={"fen": INITIAL, "moves": ["e2e4"], "profile": "deep"})
    assert response.status_code == 200
    assert response.json() == {"moves": [move.uci() for move in list(board.legal_moves)[:3]]}
    assert opened[-1].events[-2] == (
        board.fen(en_passant="fen"), 1.5, 3, {"UCI_LimitStrength": False, "Skill Level": 20},
    )
    assert opened[-1].events[-1] == "closed"
    mate = client.post(PREFIX + "/analysis", json={"fen": "7k/6Q1/6K1/8/8/8/8/8 b - - 0 1", "profile": "quick"})
    assert mate.json() == {"moves": []}
    assert len(opened) == 1


def test_stream_reports_legal_partial_results_with_depth_and_white_score(uci_stub):
    opened, _ = uci_stub
    response = client.post(PREFIX + "/analysis/stream", json={"fen": INITIAL, "moves": ["e2e4"]})
    assert response.status_code == 200
    board = chess.Board()
    board.push_uci("e2e4")
    first, alternative, next_best = [move.uci() for move in list(board.legal_moves)[:3]]
    assert [json.loads(line) for line in response.text.splitlines()] == [
        {"depth": 2, "moves": [first], "score": {"cp": -42, "mate": None}},
        {"depth": 2, "moves": [first, alternative], "score": {"cp": -42, "mate": None}},
        {"depth": 7, "moves": [next_best], "score": {"cp": None, "mate": -3}},
    ]
    assert len(opened) == 1
    assert opened[0].events[-2][1:] == (9.5, 24, 3, {"UCI_LimitStrength": False, "Skill Level": 20})
    assert opened[0].events[-1] == "closed"


def test_opponent_preempts_analysis_and_frees_the_engine_slot(uci_stub, monkeypatch):
    opened, _ = uci_stub
    popen = chess.engine.UciProtocol.popen
    monkeypatch.setattr(training_engine, "_JOB", asyncio.Lock())

    async def scenario():
        analysing = asyncio.Event()

        async def slow_analysis(*args, **kwargs):
            analysing.set()
            await asyncio.Future()

        async def popen_with_slow_analysis(command):
            transport, engine = await popen(command)
            engine.analyse = slow_analysis
            return transport, engine

        monkeypatch.setattr(chess.engine.UciProtocol, "popen", popen_with_slow_analysis)
        job = asyncio.create_task(training_engine.analyse_moves(chess.Board(), "deep"))
        await asyncio.wait_for(analysing.wait(), timeout=1)
        board = chess.Board()
        assert await training_engine.choose_move(board, 0, None) in board.legal_moves
        with pytest.raises(asyncio.CancelledError):
            await job
        assert [engine.events[-1] for engine in opened] == ["closed", "closed"]

    asyncio.run(scenario())


@pytest.mark.parametrize("failure", ["timeout", "failure", "illegal"])
def test_failed_engine_preserves_the_line_and_allows_retry(uci_stub, failure):
    opened, outcome = uci_stub
    outcome(failure)
    line = {"fen": INITIAL, "moves": ["e2e4"], "level": 2}
    failed = client.post(PREFIX + "/engine", json=line)
    assert failed.status_code == 503
    assert opened[-1].events[-1] == "closed"
    outcome("ok")
    result = client.post(PREFIX + "/engine", json=line).json()
    assert [move["uci"] for move in result["moves"]][0] == "e2e4"
    assert len(result["moves"]) == 2


def test_missing_engine_keeps_positions_available(monkeypatch, tmp_path):
    monkeypatch.setenv("STOCKFISH_PATH", str(tmp_path / "absent"))
    assert client.get(PREFIX + "/engine").status_code == 503
    assert position().json()["fen"] == INITIAL
