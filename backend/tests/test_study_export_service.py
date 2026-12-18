import chess

from app.schemas.study import StudyResponse
from app.services.game_tree_service import build_games
from app.services.study_export_service import export_study
from tests.helpers import SHORT_LJUBOJEVIC, diagram, para

YUGOSLAV = "r1bq1rk1/pp2ppbp/2np1np1/8/3NP3/2N1BP2/PPPQ2PP/R3KB1R"


def nodes_by_id(game):
    return {n["id"]: n for n in game["nodes"]}


def assert_playable(game):
    nodes = nodes_by_id(game)
    for node in game["nodes"]:
        if node["parent"] is None:
            assert node["fen"] == game["start_fen"]
            continue
        board = chess.Board(nodes[node["parent"]]["fen"])
        if node["is_null"]:
            board.push(chess.Move.null())
        else:
            move = chess.Move.from_uci(node["uci"])
            assert move in board.legal_moves, node["label"]
            assert board.san(move) == node["san"], node["label"]
            assert (node["from_square"], node["to_square"]) == (node["uci"][:2], node["uci"][2:4])
            board.push(move)
        assert board.board_fen() == node["fen"].split()[0], node["label"]
        assert node["id"] in nodes[node["parent"]]["children"]


def test_real_study_validates_against_the_api_schema(qc_study):
    parsed = StudyResponse.model_validate(qc_study)
    assert len(parsed.games) == 1 and parsed.summary.unplaced == 0
    assert parsed.model_dump()["games"][0]["title"] == "Nigel Short – Ljubomir Ljubojevic"


def test_real_study_every_move_is_playable_from_its_parent(qc_study):
    game = qc_study["games"][0]
    assert_playable(game)

    nodes = nodes_by_id(game)
    assert [nodes[i]["san"] for i in game["main_line"]] == SHORT_LJUBOJEVIC[:42]
    assert all(nodes[i]["is_main"] for i in game["main_line"])
    chain = [game["root"]] + game["main_line"]
    assert all(nodes[b]["parent"] == a for a, b in zip(chain, chain[1:]))


def test_real_study_book_text_stream_links_every_move(qc_study):
    game = qc_study["games"][0]
    nodes = nodes_by_id(game)
    moves = [seg for seg in game["content"] if seg["type"] == "move"]

    assert len(moves) == 96 and not [s for s in game["content"] if s["type"] == "unplaced"]
    assert all(seg["node"] in nodes for seg in moves)
    assert [s["text"] for s in moves[:4]] == ["1.e4", "c5", "2.Nf3", "d6"]
    diagrams = [seg for seg in game["content"] if seg["type"] == "diagram"]
    assert len(diagrams) == 7 and all(d["confirmed"] and d["source"] == "font" for d in diagrams)
    for d in diagrams:
        assert nodes[d["node"]]["fen"] == d["fen"]
        assert any(x["page"] == d["page"] and x["index"] == d["index"] for x in nodes[d["node"]]["diagrams"])


def test_real_study_summary_counts(qc_study):
    summary = qc_study["summary"]
    assert (summary["moves_in_text"], summary["moves_placed"], summary["unplaced"]) == (96, 96, 0)
    assert (summary["main_moves"], summary["variation_moves"], summary["repaired"]) == (42, 54, 0)
    assert (summary["diagrams"], summary["diagrams_confirmed"]) == (7, 7)
    assert summary["llm_calls"] == 0 and summary["llm_backend"] is None


def test_legacy_positions_view_is_kept_for_older_clients(qc_study):
    positions = qc_study["positions"]
    assert len(positions) == 7
    first = positions[0]
    assert first["fen"].startswith("rnbqkb1r/1p3ppp/p2ppn2/8/3NP3/2N1BP2/PPP3PP/R2QKB1R b")
    assert first["fen_confirmed"] is True and first["active_color"] == "b"
    board = chess.Board(first["fen"])
    for san in first["moves"]:
        board.push_san(san)
    assert first["moves"][:3] == ["Be7", "Qd2", "b5"]


def test_export_of_a_mid_game_section_with_side_line_unplaced_move_and_repair():
    result = build_games([
        para("The Yugoslav Attack", "*"),
        diagram(YUGOSLAV),
        para("9.O-O-O d5", "*"),
        para("Worse is 9...Bd7 10.g4 Rc8 11.Rxh7 and wins."),
        para("10.exd5 Nxd5 11.Nxc6 bxc6 12.Bd4 e5 13.Bc5 Be6 14.Ne4 Re8 15.h4 h6 16.g4 Qc7 17.g5 h5 18.Bc4 Red8 "
             "19.Qf2 a5 20.Rd3 Nf4 21.Rxd8+ Rxd8 22.Be7", "*"),
    ], bold_mode=True)
    study = export_study(result, {"pages": 1})
    StudyResponse.model_validate(study)
    game = study["games"][0]

    assert game["kind"] == "fragment" and game["start_source"] == "diagram"
    assert game["start_fen"] == YUGOSLAV + " w KQ - 0 9"
    assert game["side_to_move_known"] is True
    assert_playable(game)

    assert [u["text"] for u in game["unresolved"]] == ["11.Rxh7"]
    unplaced = [seg for seg in game["content"] if seg["type"] == "unplaced"]
    assert [seg["text"] for seg in unplaced] == ["11.Rxh7"] and unplaced[0]["reason"]
    assert game["stats"]["unplaced"] == 1
    assert game["stats"]["moves_placed"] == game["stats"]["moves_in_text"] - 1
    assert study["summary"]["unplaced"] == 1 and study["summary"]["pages"] == 1

    nodes = nodes_by_id(game)
    side = next(n for n in game["nodes"] if n["label"] == "9...Bd7")
    assert not side["is_main"] and nodes[side["parent"]]["label"] == "9.O-O-O"
    assert side["lead_in"] == "Worse is"
    start_diagrams = [seg for seg in game["content"] if seg["type"] == "diagram"]
    assert start_diagrams[0]["role"] == "start" and start_diagrams[0]["node"] == game["root"]


def test_export_marks_repaired_moves_with_the_printed_text():
    result = build_games([para("1.e4 e5 2.Nf3 Nc6 3.Bb5 a6 4.Ba4 Nf6 5.O-O Be7 6.Rel b5", "*")], bold_mode=True)
    study = export_study(result)
    StudyResponse.model_validate(study)
    node = next(n for n in study["games"][0]["nodes"] if n["label"] == "6.Re1")

    assert node["repaired"] is True and node["repair_source"] == "ocr" and node["original"] == "6.Rel"
    assert study["summary"]["repaired"] == 1


def test_export_bare_position_and_threat():
    result = build_games([
        para("1.e4 e5 2.Nf3", "*"),
        para("White threatens 3.Nxe5 already."),
        para("Exercise", "*"),
        diagram("6k1/5ppp/8/8/8/8/5PPP/3R2K1", page=2),
        para("Find the win.", page=2),
    ], bold_mode=True)
    study = export_study(result)
    StudyResponse.model_validate(study)
    game, position = study["games"]

    assert_playable(game)
    null = next(n for n in game["nodes"] if n["is_null"])
    assert null["uci"] is None and null["san"] in (None, "--") and null["fen"].split()[1] == "w"
    threat = next(n for n in game["nodes"] if n["label"] == "3.Nxe5")
    assert threat["parent"] == null["id"]

    assert position["kind"] == "position" and position["main_line"] == []
    assert position["side_to_move_known"] is False
    assert study["summary"]["games"] == 1 and study["summary"]["positions"] == 1


def test_export_of_nothing():
    study = export_study(build_games([]))
    parsed = StudyResponse.model_validate(study)
    assert parsed.games == [] and parsed.positions == [] and parsed.summary.moves_in_text == 0
