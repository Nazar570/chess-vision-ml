import re

import chess

from app.services.book_layout_service import Paragraph
from app.services.game_tree_service import GameTreeBuilder, build_games, detect_bold_mode, placement_distance
from app.services.notation_service import normalize_notation
from app.services.study_export_service import export_book_pages

from tests.helpers import SHORT_LJUBOJEVIC, diagram, find_node, line_sans, main_sans, para

START = chess.STARTING_FEN
YUGOSLAV = "r1bq1rk1/pp2ppbp/2np1np1/8/3NP3/2N1BP2/PPPQ2PP/R3KB1R"


def build(elements, **kwargs):
    kwargs.setdefault("bold_mode", True)
    return build_games(elements, **kwargs)


def assert_tree_is_legal(game):
    for node in game.nodes:
        if node.parent is None:
            continue
        board = node.parent.board.copy(stack=False)
        if node.is_null:
            board.push(chess.Move.null())
        else:
            assert node.move in board.legal_moves, node.label
            assert board.san(node.move).rstrip("+#") == node.san.rstrip("+#"), node.label
            board.push(node.move)
        assert board.board_fen() == node.board.board_fen(), node.label
        assert board.turn == node.board.turn, node.label


def test_qc_game_main_line_matches_the_book(qc_elements):
    elements, body_size = qc_elements
    result = build_games(elements, body_size=body_size)

    assert result.bold_mode is True
    assert len(result.games) == 1
    game = result.games[0]
    assert game.kind == "game"
    assert game.title == "Nigel Short – Ljubomir Ljubojevic"
    assert game.root.board.fen() == START
    assert main_sans(game) == SHORT_LJUBOJEVIC[:42]
    assert game.main_line[-1].label == "21...Rfe8"


def test_qc_game_places_every_printed_move(qc_elements):
    elements, body_size = qc_elements
    result = build_games(elements, body_size=body_size)
    game = result.games[0]

    assert game.unresolved == [] and result.orphan_moves == []
    assert game.tokens_total == 96
    assert sum(1 for n in game.nodes if n.parent is not None and not n.is_null) == 96
    assert not any(n.repaired for n in game.nodes)
    assert_tree_is_legal(game)


def test_qc_game_side_lines_branch_from_the_right_moves(qc_elements):
    elements, body_size = qc_elements
    game = build_games(elements, body_size=body_size).games[0]

    h5 = find_node(game, "14.h5")
    assert h5.parent.label == "13...Nd7" and h5.parent.is_main and not h5.is_main
    assert line_sans(h5) == ["h5", "Ne5", "f4", "Ng4", "Rg1", "Nxe3", "Qxe3"]

    ne5 = [n for n in game.nodes if n.label == "14...Ne5" and n.parent.label == "14.Ne2"][0]
    assert line_sans(ne5)[:5] == ["Ne5", "Nd4", "Bb7", "h5", "Rc8"]

    bc5 = find_node(game, "17...Bc5")
    assert bc5.parent.label == "17.Qe1"
    assert line_sans(bc5) == ["Bc5", "f4", "Bxd4", "Bxd4", "Nf3", "Qe3", "Nxd4", "Rxd4", "Qa5", "a3", "dxe4", "Bg2"]

    qb6 = find_node(game, "19...Qb6")
    assert qb6.parent.label == "19.Qxe3"
    assert sorted(child.label for child in qb6.children) == ["20.e5", "20.g6"]

    fxe6 = find_node(game, "21...fxe6")
    assert fxe6.parent.label == "21.Nxe6"
    assert line_sans(fxe6) == ["fxe6", "Bxe6+", "Kh8", "Rd7", "Bc8", "Rxe7"]


def test_qc_game_threat_is_a_null_move_not_an_illegal_move(qc_elements):
    elements, body_size = qc_elements
    game = build_games(elements, body_size=body_size).games[0]

    threat = find_node(game, "17...Nxf3")
    assert threat.parent.is_null and threat.parent.parent.label == "16...Rc8"
    assert threat.lead_in == "threatening"
    assert find_node(game, "17.Qg2").parent.label == "16...Rc8"


def test_qc_game_diagrams_confirm_positions(qc_elements):
    elements, body_size = qc_elements
    result = build_games(elements, body_size=body_size)

    assert [d.role for d in result.diagrams] == ["checkpoint"] * 7
    assert [d.node.label for d in result.diagrams] == [
        "7.f3", "11...Nc6", "15...Ng4", "14...d5", "16.Bh3", "20...dxe4", "23.Rd7",
    ]
    for record in result.diagrams:
        assert record.element.placement == record.node.board.board_fen()
    assert [d.node.is_main for d in result.diagrams] == [True, True, False, True, True, True, False]


def test_qc_game_notes_are_the_books_words(qc_elements):
    elements, body_size = qc_elements
    game = build_games(elements, body_size=body_size).games[0]

    assert find_node(game, "7.f3").comment.startswith("Given that I had defeated Garry Kasparov")
    assert find_node(game, "12.Nxc6").comment.startswith("An important decision")
    assert find_node(game, "14.h5").lead_in == "Even the crude:"
    assert find_node(game, "15.h5").lead_in == "More accurate was"
    assert find_node(game, "16.h6").comment.startswith("with multiple threats")
    assert find_node(game, "17.f4").comment == "would have reduced Black’s options."
    assert find_node(game, "23.Bg2").comment == "and Black has been allowed to solve his problems."

    for label in ("1.e4", "5...a6", "10.O-O-O", "13.g5", "18.f4", "20.Kb1"):
        node = find_node(game, label)
        assert node.comment == "" and node.lead_in == "", label


def test_qc_game_no_note_text_is_invented(qc_elements):
    elements, body_size = qc_elements
    game = build_games(elements, body_size=body_size).games[0]

    def squash(text):
        return re.sub(r"\s+", " ", normalize_notation(text)).strip()

    book = squash(" ".join(el.text for el in elements if isinstance(el, Paragraph)))
    checked = 0
    for node in game.nodes:
        for note in (node.lead_in, node.comment):
            for part in filter(None, (squash(p) for p in (note or "").split("\n"))):
                assert part in book, f"{node.label}: {part!r}"
                checked += 1
    assert checked > 40


def test_workbook_sections_start_from_their_diagrams(workbook_elements):
    elements, body_size = workbook_elements
    result = build_games(elements, body_size=body_size)
    by_title = {g.title: g for g in result.games}

    ex1 = by_title["Notation Example 1"]
    assert ex1.kind == "fragment" and ex1.root.board.fen() == "4k3/8/8/8/6N1/8/3P4/4K3 w - - 0 1"
    assert main_sans(ex1) == ["d4"]

    ex2 = by_title["Notation Example 2"]
    assert ex2.root.board.fen() == "3rk3/5pbp/6p1/8/8/5N1P/5PP1/4K2R w K - 0 1"
    assert main_sans(ex2) == ["O-O"]

    assert main_sans(by_title["Notation Example 3"]) == ["Bxd7+"]
    for game in result.games:
        assert_tree_is_legal(game)
    assert all(not g.unresolved for g in result.games) and not result.orphan_moves


def test_workbook_move_uses_the_earlier_of_two_diagrams(workbook_elements):
    elements, body_size = workbook_elements
    result = build_games(elements, body_size=body_size)
    skewer = next(g for g in result.games if g.title == "Skewer")

    assert skewer.subtitle == "CHAPTER 7"
    assert skewer.root.board.board_fen() == "r2k4/8/8/8/8/8/2K4R/8"
    assert main_sans(skewer) == ["Rh8+", "Kc7", "Rxa8"]
    confirmed = [d for d in result.diagrams if d.game is skewer and d.role == "checkpoint" and d.node.label]
    assert [(d.node.label, d.element.placement) for d in confirmed] == [("1.Rh8+", "r2k3R/8/8/8/8/8/2K5/8")]


def test_workbook_exercises_are_positions_with_side_to_move(workbook_elements):
    elements, body_size = workbook_elements
    result = build_games(elements, body_size=body_size)
    positions = [g for g in result.games if g.kind == "position"]

    assert [g.title for g in positions] == [f"Position {n}" for n in range(199, 204)]
    assert [g.root.board.turn for g in positions] == [chess.BLACK, chess.WHITE, chess.WHITE, chess.WHITE, chess.BLACK]
    assert all(g.turn_known and not g.main_line for g in positions)
    assert positions[0].root.board.board_fen() == "8/8/2k5/8/8/8/2K4R/r7"


def test_section_starting_mid_game_uses_the_diagram_not_the_initial_position():
    result = build([
        para("Chapter 3", "*", size=16),
        para("The Yugoslav Attack", "*"),
        diagram(YUGOSLAV),
        para("9.O-O-O d5 10.exd5 Nxd5", "*"),
        para("Black equalises."),
        para("11.Nxc6 bxc6", "*"),
    ])
    game = result.games[0]

    assert game.kind == "fragment" and game.title == "The Yugoslav Attack"
    assert game.root.board.fen() == YUGOSLAV + " w KQ - 0 9"
    assert [n.label for n in game.main_line] == ["9.O-O-O", "9...d5", "10.exd5", "10...Nxd5", "11.Nxc6", "11...bxc6"]
    assert result.diagrams[0].role == "start"
    assert_tree_is_legal(game)


def test_bold_rule_sentence_stays_in_the_text_instead_of_replacing_the_chapter_title():
    rule = "(1) “Development” is the strategic advance of forces toward the border."
    result = build([
        para("Chapter 1 The Center and Development", "*", size=16),
        para("When we say center in chess, we mean the four squares e4, d4, e5, d5."),
        para(rule, "*"),
        para("1.e4 e5 2.Nf3 Nc6", "*"),
    ])
    game = result.games[0]

    assert game.title == "Chapter 1 The Center and Development"
    assert [b.paragraph.text for b in game.blocks if b.kind == "text"][:2] == [
        "When we say center in chess, we mean the four squares e4, d4, e5, d5.", rule,
    ]


def test_black_to_move_start_is_taken_from_the_move_number():
    after_e4_e5 = "rnbqkbnr/pppp1ppp/8/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R"
    result = build([diagram(after_e4_e5), para("2...Nc6 3.Bb5 a6", "*")])
    game = result.games[0]

    assert game.root.board.turn == chess.BLACK and game.root.board.fullmove_number == 2
    assert [n.label for n in game.main_line] == ["2...Nc6", "3.Bb5", "3...a6"]


def test_brackets_nest_and_return_to_the_line_they_interrupt():
    result = build([
        diagram(YUGOSLAV),
        para("9.O-O-O d5", "*"),
        para("Worse is 9...Bd7 10.g4 Rc8 (10...Ne5 11.h4 (11.Be2 Rc8) 11...Rc8) 11.h4 with an attack."),
        para("10.exd5 Nxd5", "*"),
    ])
    game = result.games[0]

    bd7 = find_node(game, "9...Bd7")
    assert bd7.parent.label == "9.O-O-O" and bd7.lead_in == "Worse is"
    assert line_sans(bd7) == ["Bd7", "g4", "Rc8", "h4"]
    outer_h4 = [n for n in game.nodes if n.label == "11.h4" and n.parent.label == "10...Rc8"][0]
    assert outer_h4.comment == "with an attack."

    ne5 = find_node(game, "10...Ne5")
    assert ne5.parent.label == "10.g4"
    assert line_sans(ne5) == ["Ne5", "h4", "Rc8"]
    be2 = find_node(game, "11.Be2")
    assert be2.parent.label == "10...Ne5" and line_sans(be2) == ["Be2", "Rc8"]

    assert main_sans(game) == ["O-O-O", "d5", "exd5", "Nxd5"]
    assert not game.unresolved
    assert_tree_is_legal(game)


def test_alternative_for_an_earlier_move_goes_back_to_that_move():
    result = build([
        para("1.e4 e5 2.Nf3 Nc6 3.Bb5 a6 4.Ba4", "*"),
        para("Instead of 2...Nc6 Black can play 2...Nf6 3.Nxe5 d6, the Petroff. Also 1...c5 is popular."),
        para("4...Nf6", "*"),
    ])
    game = result.games[0]

    petroff = find_node(game, "2...Nf6")
    assert petroff.parent.label == "2.Nf3" and line_sans(petroff) == ["Nf6", "Nxe5", "d6"]
    assert find_node(game, "1...c5").parent.label == "1.e4"
    assert main_sans(game) == ["e4", "e5", "Nf3", "Nc6", "Bb5", "a6", "Ba4", "Nf6"]
    assert sum(1 for n in game.nodes if n.label == "2...Nc6") == 1


def test_squares_and_piece_names_in_prose_are_not_moves():
    result = build([
        para("1.e4 e5 2.Nf3 Nc6", "*"),
        para("White eyes the pawn on e5 and the d4-square; after ...d6 or ...Bc5 Black holds. The knight on f3 is fine."),
        para("3.Bb5 a6", "*"),
    ])
    game = result.games[0]

    assert main_sans(game) == ["e4", "e5", "Nf3", "Nc6", "Bb5", "a6"]
    assert len(game.nodes) == 7 and not game.unresolved


def test_illegal_move_is_reported_not_guessed():
    result = build([
        para("1.e4 e5 2.Nf3 Nc6", "*"),
        para("A blunder would be 2...Qh4 3.Rxh4 and the queen is lost."),
        para("3.Bb5 a6", "*"),
    ])
    game = result.games[0]

    assert line_sans(find_node(game, "2...Qh4")) == ["Qh4"]
    assert [u["text"] for u in game.unresolved] == ["3.Rxh4"]
    assert game.unresolved[0]["reason"]
    assert main_sans(game) == ["e4", "e5", "Nf3", "Nc6", "Bb5", "a6"]
    assert_tree_is_legal(game)


def test_moves_after_an_unplaced_move_are_not_played_from_the_wrong_position():
    result = build([
        para("1.e4 e5 2.Nf3 Nc6", "*"),
        para("Not 2...Qh4 3.Rxh4 Nf6 4.d3 when White is winning."),
        para("3.Bb5", "*"),
    ])
    game = result.games[0]

    assert [u["text"] for u in game.unresolved] == ["3.Rxh4", "Nf6", "4.d3"]
    assert main_sans(game) == ["e4", "e5", "Nf3", "Nc6", "Bb5"]


def test_single_possible_misprint_is_repaired_and_flagged():
    result = build([para("1.e4 e5 2.Nf3 Nc6 3.Bb5 a6 4.Ba4 Nf6 5.O-O Be7 6.Rel b5 7.8b3 d6", "*")])
    game = result.games[0]

    assert main_sans(game)[10:] == ["Re1", "b5", "Bb3", "d6"]
    repaired = [(n.label, n.original, n.repair_source) for n in game.nodes if n.repaired]
    assert repaired == [("6.Re1", "6.Rel", "ocr"), ("7.Bb3", "7.8b3", "ocr")]
    assert not game.unresolved


def test_ambiguous_misprint_is_decided_by_the_moves_that_follow():
    line = ("1.e4 e5 2.Nf3 Nc6 3.Bb5 a6 4.Ba4 Nf6 5.O-O Be7 6.Re2 b5 7.Bb3 d6 8.c3 O-O "
            "9.h3 Nb8 10.d4 Nbd7 11.Nbd2 Bb7 12.Bc2 Re8 13.Nf1 Bf8")
    game = build([para(line, "*")]).games[0]

    node = find_node(game, "6.Re1")
    assert node.repaired and node.original == "6.Re2" and node.repair_source == "lookahead"
    assert main_sans(game)[-2:] == ["Nf1", "Bf8"] and not game.unresolved


def test_ambiguous_misprint_without_evidence_stays_unplaced():
    game = build([para("1.e4 e5 2.Nf3 Nc6 3.Bb5 a6 4.Ba4 Nf6 5.O-O Be7 6.Re2", "*")]).games[0]

    assert main_sans(game)[-1] == "Be7"
    assert [u["text"] for u in game.unresolved] == ["6.Re2"]


def test_repair_does_not_change_the_piece():
    result = build([
        para("1.e4 e5 2.Nf3 Nc6 3.Bb5 a6", "*"),
        para("Or 3...Nd4 4.Bxd7+ Kxd7 5.Qg4 with nonsense."),
    ])
    game = result.games[0]

    assert [u["text"] for u in game.unresolved] == ["5.Qg4"]
    assert not any(n.repaired for n in game.nodes)


def test_repair_hook_is_used_only_for_legal_answers():
    calls = []

    def hook(fen, token, context, legal_sans):
        calls.append((token, context))
        return {"6.Re2": "Re1", "7.Zz9": "Qh5"}.get(token)

    game = build(
        [para("1.e4 e5 2.Nf3 Nc6 3.Bb5 a6 4.Ba4 Nf6 5.O-O Be7 6.Re2", "*")], repair_hook=hook
    ).games[0]
    node = find_node(game, "6.Re1")
    assert node.repaired and node.repair_source == "llm" and node.original == "6.Re2"
    assert calls and calls[0][0] == "6.Re2" and "6.Re2" in calls[0][1]

    game = build([para("1.e4 e5 2.Nf3 Nc6 3.Bb5 a6 4.Ba4 Nf6 5.O-O Be7 6.Re2", "*")],
                 repair_hook=lambda *a: "Rd4").games[0]
    assert [u["text"] for u in game.unresolved] == ["6.Re2"]


def test_note_ends_at_a_heading():
    result = build([
        diagram(YUGOSLAV),
        para("9.O-O-O d5", "*"),
        para("The main line."),
        para("A general rule", "*"),
        para("Advice that is not about the last move."),
        para("10.exd5 Nxd5", "*"),
    ])
    game = result.games[0]

    assert main_sans(game) == ["O-O-O", "d5", "exd5", "Nxd5"]
    assert find_node(game, "9...d5").comment == "The main line."
    texts = [seg.text for block in game.blocks for seg in block.segments]
    assert "Advice that is not about the last move." in texts
    assert not any("Advice" in (n.comment + n.lead_in) for n in game.nodes)


def test_short_closing_remark_stays_with_its_game():
    result = build([
        para("Game 1", "*", size=14),
        para("1.e4 e5 2.Qh5 Ke7 3.Qxe5#", "*"),
        para("Black resigned."),
        para("CHAPTER 2"),
        para("Game 2", "*", size=14),
        para("1.d4 d5", "*"),
    ])
    first, second = result.games

    assert find_node(first, "3.Qxe5#").comment == "Black resigned."
    assert "CHAPTER 2" not in find_node(first, "3.Qxe5#").comment
    assert second.title == "Game 2" and main_sans(second) == ["d4", "d5"]
    assert second.root.comment == ""


def test_workbook_notes_do_not_leak_into_the_next_exercise(workbook_elements):
    elements, body_size = workbook_elements
    skewer = next(g for g in build_games(elements, body_size=body_size).games if g.title == "Skewer")

    assert find_node(skewer, "2.Rxa8").comment == (
        "In order to solve the problems in this chapter, look for enemy pieces aligned on the same file, "
        "rank or diagonal."
    )


def test_two_games_are_split_and_titled():
    result = build([
        para("Game 1", "*", size=14), para("Smith - Jones", "*"),
        para("1.d4 d5 2.c4 e6", "*"), para("A solid choice."), para("3.Nc3 Nf6 1-0", "*"),
        para("Game 2", "*", size=14), para("Brown - White", "*"),
        para("1.e4 c5 2.Nf3 d6", "*"), para("Or 2...e6 3.d4 cxd4 4.Nxd4."),
    ])

    assert [(g.kind, g.title, g.result) for g in result.games] == [
        ("game", "Smith - Jones", "1-0"), ("game", "Brown - White", None),
    ]
    assert main_sans(result.games[0]) == ["d4", "d5", "c4", "e6", "Nc3", "Nf6"]
    assert main_sans(result.games[1]) == ["e4", "c5", "Nf3", "d6"]
    assert find_node(result.games[1], "2...e6").parent.label == "2.Nf3"


def test_skipped_moves_resume_from_the_next_diagram_as_a_gap():
    result = build([
        para("Karpov - Korchnoi", "*", size=14),
        para("1.e4 c5 2.Nf3 d6 3.d4 cxd4 4.Nxd4 Nf6 5.Nc3 g6", "*"),
        para("We skip the well-known theory."),
        diagram(YUGOSLAV),
        para("9.Bc4 Bd7 10.h4", "*"),
    ])
    first, second = result.games

    assert first.kind == "game" and main_sans(first)[-1] == "g6" and first.continuity == "full"
    assert second.kind == "fragment" and second.continuity == "gap" and second.gap_reason
    assert second.title == "Karpov - Korchnoi"
    assert second.root.board.fen().startswith(YUGOSLAV + " w")
    assert [n.label for n in second.main_line] == ["9.Bc4", "9...Bd7", "10.h4"]
    assert not first.unresolved and not second.unresolved


def test_diagram_without_moves_is_a_bare_position():
    result = build([
        para("Exercise 7", "*"),
        diagram("6k1/5ppp/8/8/8/8/5PPP/3R2K1", turn="w"),
        para("White to move and win."),
    ])
    game = result.games[0]

    assert game.kind == "position" and not game.main_line
    assert game.root.board.fen().startswith("6k1/5ppp/8/8/8/8/5PPP/3R2K1 w")
    assert game.turn_known is True
    assert result.diagrams[0].role == "unlinked"


def test_side_to_move_is_unknown_for_an_unmarked_diagram():
    game = build([diagram("6k1/5ppp/8/8/8/8/5PPP/3R2K1"), para("A typical back-rank position.")]).games[0]
    assert game.kind == "position" and game.turn_known is False


def test_caption_states_the_side_to_move():
    game = build([diagram("6k1/5ppp/8/8/8/8/5PPP/3R2K1"), para("Black to move")]).games[0]
    assert game.turn_known is True and game.root.board.turn == chess.BLACK


def test_text_of_one_exercise_is_not_repeated_under_the_next():
    result = build([
        para("We start with easy questions."),
        diagram("6k1/5ppp/8/8/8/8/5PPP/3R2K1"),
        para("1. \u25cb"),
        para("Find out what both sides can do!"),
        diagram("4k3/1p3pp1/p3b2p/8/8/5PN1/PPP3P1/3K4"),
        para("2. \u25cf"),
        para("The pawn on a2 is not protected. What do you think?"),
        diagram("3k4/ppp3pp/8/1N6/8/P6P/P1P1K1P1/7n"),
        para("3. Can White capture the pawn on a7?"),
    ])
    texts = [[b.paragraph.text for b in g.blocks if b.paragraph is not None] for g in result.games]

    assert [g.title for g in result.games] == ["Position 1", "Position 2", "Position 3"]
    assert texts == [
        ["We start with easy questions.", "1. \u25cb", "Find out what both sides can do!"],
        ["2. \u25cf", "The pawn on a2 is not protected. What do you think?"],
        ["3. Can White capture the pawn on a7?"],
    ]
    assert [g.root.board.turn for g in result.games[:2]] == [chess.WHITE, chess.BLACK]


def test_book_without_bold_takes_the_first_line_as_main_line():
    elements = [
        para("Game 12"),
        para("1.e4 e5 2.Nf3 Nc6 3.Bc4 Bc5"),
        para("The Italian. 3...Nf6 4.Ng5 d5 leads to wild play."),
        para("4.c3 Nf6 5.d4 exd4"),
    ]
    assert detect_bold_mode(elements) is False
    game = build_games(elements).games[0]

    assert main_sans(game) == ["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5", "c3", "Nf6", "d4", "exd4"]
    assert find_node(game, "3...Nf6").parent.label == "3.Bc4"
    assert not find_node(game, "3...Nf6").is_main


def test_long_algebraic_and_en_passant():
    game = build([para("1.e2-e4 c7-c5 2.e4-e5 d7-d5 3.exd6 Qxd6", "*")]).games[0]
    assert main_sans(game) == ["e4", "c5", "e5", "d5", "exd6", "Qxd6"]
    assert game.main_line[4].board.piece_at(chess.D5) is None


def test_placement_distance_counts_differing_squares():
    assert placement_distance(YUGOSLAV, YUGOSLAV) == 0
    assert placement_distance("8/8/8/8/8/8/8/K6k", "8/8/8/8/8/8/8/1K5k") == 2


def test_move_without_number_at_the_top_of_a_page_continues_the_game():
    result = build([
        para("1.e4 e5 2.Nf3 Nc6 3.Bb5", "*", page=1),
        para("Part I: Typical pawns", page=2),
        para("a6 4.Ba4 Nf6 5.O-O Be7", "*", page=2),
    ])
    game = result.games[0]
    assert main_sans(game) == ["e4", "e5", "Nf3", "Nc6", "Bb5", "a6", "Ba4", "Nf6", "O-O", "Be7"]
    assert game.unresolved == []


def test_impossible_move_without_number_is_reported():
    result = build([
        para("1.e4 e5 2.Nf3 Nc6 3.Bb5", "*", page=1),
        para("Kd4 4.Ba4 Nf6", "*", page=2),
    ])
    assert [item["text"] for item in result.games[0].unresolved][0] == "Kd4"


def test_square_at_the_start_of_a_sentence_is_not_a_move():
    result = build([
        para("1.e4 e5 2.Nf3 Nc6 3.Bb5", "*"),
        para("d5 is weak now and White will try to use it."),
    ])
    game = result.games[0]
    assert len(game.main_line) == 5
    assert game.unresolved == []


def test_bold_variation_is_not_continued_from_the_main_line():
    result = build([
        para("1.e4 e5 2.Nf3 Nc6 3.Bb5 a6", "*"),
        para("Black missed a stronger reply."),
        para("3...Nf6 4.O-O Nxe4 5.d4", "*"),
    ])
    game = result.games[0]
    assert main_sans(game) == ["e4", "e5", "Nf3", "Nc6", "Bb5", "a6"]
    assert line_sans(find_node(game, "3...Nf6")) == ["Nf6", "O-O", "Nxe4", "d4"]


def test_paragraph_with_the_end_of_one_game_and_the_start_of_another():
    text = "7.Bb3 d6 8.c3 O-O is the usual line. 1.d4 d5 2.c4 e6 was played in the next game."
    paragraph = para(text, "*")
    first = para("1.e4 e5 2.Nf3 Nc6 3.Bb5 a6 4.Ba4 Nf6 5.O-O Be7 6.Re1 b5", "*")
    result = build([first, paragraph])
    assert len(result.games) == 2
    for game in result.games:
        nodes = {id(node) for node in game.nodes}
        for block in game.blocks:
            assert all(id(s.node) in nodes for s in block.segments if s.node is not None)
    page = export_book_pages(result, {1: [first, paragraph]})[0]
    printed = "".join(item.get("text", "") for item in page["content"])
    assert printed == first.text + text


def test_failed_paragraph_does_not_stop_the_book(monkeypatch):
    read = GameTreeBuilder._place_side

    def fail_once(self, tok, *args):
        if tok.san == "Nf6":
            raise KeyError(9)
        return read(self, tok, *args)

    monkeypatch.setattr(GameTreeBuilder, "_place_side", fail_once)
    result = build([
        para("1.e4 e5 2.Nf3 Nc6 3.Bb5 a6", "*"),
        para("Also possible is 3...Nf6 4.O-O here.", page=2),
        para("4.Ba4 Nf6 5.O-O", "*", page=2),
    ])
    game = result.games[0]
    assert result.failed_pages == [2]
    assert [item["text"] for item in game.unresolved] == ["3...Nf6", "4.O-O"]
    assert main_sans(game)[-3:] == ["Ba4", "Nf6", "O-O"]
    assert game.tokens_total == 11
