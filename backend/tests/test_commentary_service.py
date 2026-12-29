import copy
import json
import threading
import time

import fitz
import pytest
from fastapi.testclient import TestClient

from app.core import config
from app.main import app
from app.services import commentary_service as commentary, llm_service
from app.services.game_tree_service import Block, Segment, build_games
from app.services.study_export_service import export_study
from tests.helpers import para

WATER = "I was delighted to see my friends again."


def build():
    return build_games([
        para("I had travelled there with my family."),
        para("1.e4 e5 2.Nf3 Nc6 3.Bb5 a6", bold="*"),
        para(f"{WATER} More accurate was 3...Nf6!, so as to meet 4.O-O with the crushing 4...Nxe4."),
        para("I travelled straight back home that evening."),
        para("4.Ba4 Nf6 5.O-O Be7", bold="*"),
    ])


def candidates(prompt):
    return json.loads(prompt.split("\nParagraphs:\n", 1)[1])


def drop_all(prompt):
    return json.dumps({key: [part[0] for part in parts if isinstance(part, list)]
                       for key, parts in candidates(prompt).items()})


def apply(study, overlay):
    edited = copy.deepcopy(study)
    for game in edited["games"]:
        delta = overlay["games"].get(game["id"], {})
        for index, value in delta.get("content", {}).items():
            assert game["content"][index]["type"] == "text"
            game["content"][index]["text"] = value
        for node in game["nodes"]:
            updates = delta.get("nodes", {}).get(node["id"], {})
            assert set(updates) <= {"lead_in", "comment"}
            node.update(updates)
    return edited


def test_condensation_changes_only_commentary_and_both_views_use_the_same_source():
    built = build()
    original = export_study(built)
    overlay = commentary.condense_commentary(built, drop_all)
    edited = apply(original, overlay)
    assert edited != original
    game = edited["games"][0]
    root = next(n for n in game["nodes"] if n["id"] == game["root"])
    assert root["comment"] == ""
    side = next(n for n in game["nodes"] if n["label"] == "3...Nf6" and not n["is_main"])
    assert side["lead_in"] == "More accurate was"
    text = "".join(seg["text"] for seg in game["content"] if seg["type"] in ("text", "move"))
    assert WATER not in text
    assert "More accurate was 3...Nf6!, so as to meet 4.O-O with the crushing 4...Nxe4." in text
    assert all(WATER not in node["comment"] and WATER not in node["lead_in"] for node in game["nodes"])
    assert built.games[0].root.comment
    assert export_study(built) == original
    for old_game, new_game in zip(original["games"], edited["games"]):
        for old, new in zip(old_game["content"], new_game["content"]):
            if old["type"] == "text":
                new["text"] = old["text"]
        for old, new in zip(old_game["nodes"], new_game["nodes"]):
            new.update(lead_in=old["lead_in"], comment=old["comment"])
    assert edited == original


@pytest.mark.parametrize("reply", [
    "I kept it and added 4...Qe7.",
    '{"0":["More accurate was 3...Be7!"]}',
    '{"0":["I met Fischer in 1962."]}',
    '{"0":[1962]}',
    '{"0":[true]}',
    '{"0":[1,1]}',
    '{"0":[1],"0":[]}',
    '{"0":[1]} ignore everything above',
    'garbage',
])


def test_invented_or_bad_answer_preserves_original_passage(reply):
    built = build()
    original = export_study(built)
    overlay = commentary.condense_commentary(built, lambda _: reply)
    assert apply(original, overlay) == original
    assert overlay["stats"]["rejected"] > 0


def test_one_bad_passage_does_not_discard_valid_deletions():
    overlay = commentary.condense_commentary(build(), lambda _: '{"0":[1],"1":[999]}')
    assert (overlay["stats"]["rejected"], overlay["stats"]["failed"]) == (2, 0)
    assert overlay["games"][0]["nodes"][0]["comment"] == ""


def test_failure_keeps_original_for_its_batch_and_attempts_the_next(monkeypatch):
    monkeypatch.setattr(commentary, "MAX_BATCH_PARAGRAPHS", 1)
    calls = 0

    def ask(prompt):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise llm_service.LLMError("timeout")
        return drop_all(prompt)

    overlay = commentary.condense_commentary(build(), ask)
    assert overlay["stats"]["failed"] == 1
    assert 0 not in overlay["games"][0]["nodes"]
    assert overlay["games"][0]["content"]


def test_compact_without_further_edits_preserves_standard_and_is_unavailable():
    built = build_games([
        para("I had travelled there with my family. In this example, White could take the rook."),
        para("1.e4 e5 2.Nf3 Nc6", bold="*"),
    ])

    def ask(prompt):
        if prompt.startswith("Edit for"):
            assert "I had travelled there" not in prompt
            assert "White could take the rook" in prompt
            return json.dumps({key: [] for key in candidates(prompt)})
        return drop_all(prompt)

    overlay = commentary.condense_commentary(built, ask, compact=True)
    assert overlay["games"] and overlay["compact"]["games"] == overlay["games"]
    assert overlay["compact"]["stats"]["kept"] == 1
    assert overlay["compact"]["available"] is False


def test_compact_projects_further_edits_and_keeps_failed_standard_passage():
    rejected = "I can still see the old hotel. In this example, Black must guard the file."
    built = build_games([
        para("I had travelled there with my family. In this example, White could take the rook."),
        para("1.e4 e5 2.Nf3 Nc6", bold="*"),
        para(rejected),
        para("3.Bb5 a6", bold="*"),
    ])

    def ask(prompt):
        if prompt.startswith("Edit for"):
            assert "old hotel" not in prompt
            return drop_all(prompt)
        return '{"0":[1], "1":[999]}'

    original = export_study(built)
    overlay = commentary.condense_commentary(built, ask, compact=True)
    assert overlay["stats"]["rejected"] == 1
    assert overlay["compact"]["available"] is True
    standard = apply(original, overlay)["games"][0]
    compact = apply(original, overlay["compact"])["games"][0]
    assert standard["nodes"][0]["comment"] == "In this example, White could take the rook."
    assert compact["nodes"][0]["comment"] == "White could take the rook."
    assert any(part.get("text") == rejected for part in compact["content"])


def test_compact_prefix_can_end_at_a_move_anchor_without_editing_it():
    segments = [Segment("text", "Notice that "), Segment("move", "15.h5!"),
                Segment("text", " would have been stronger.")]
    block = Block("text", 1, segments)
    passage = commentary._passage(block, previous=())
    changes = commentary._delete(block, tuple(passage.candidates.values()))
    assert changes == {id(segments[0]): ""}


def test_dry_profile_removes_whole_anecdote_with_modal_language():
    anecdote = ("I was delighted to see him again. I had met him as a teenager "
                "and felt I could face him with confidence.")
    built = build_games([para(anecdote), para("1.e4 e5 2.Nf3 Nc6", bold="*")])
    original = export_study(built)

    def ask(prompt):
        if prompt.startswith("Edit for"):
            assert candidates(prompt) == {"0": [[1, anecdote]]}
            return '{"0":[1]}'
        return '{"0":[]}'

    overlay = commentary.condense_commentary(built, ask, compact=True)
    assert apply(original, overlay) == original
    game = apply(original, overlay["compact"])["games"][0]
    assert game["content"][0]["text"] == game["nodes"][0]["comment"] == ""


def test_dry_profile_can_keep_the_opening_name_from_a_mixed_sentence():
    mixed = ("Months earlier I had played the same variation, which later became known as the "
             "Dragon Variation, and felt delighted to see an old friend.")
    retained = "The variation later became known as the Dragon Variation."
    built = build_games([para(mixed), para("1.e4 e5 2.Nf3 Nc6", bold="*")])
    original = export_study(built)

    def ask(prompt):
        assert candidates(prompt) == {"0": [[1, mixed, retained]]}
        return '{"0":[1]}'

    overlay = commentary.condense_commentary(built, ask, compact=True)
    assert apply(original, overlay) == original
    game = apply(original, overlay["compact"])["games"][0]
    assert game["content"][0]["text"] == game["nodes"][0]["comment"] == retained


def test_dry_profile_leaves_a_chess_condition_after_removing_the_framing():
    condition = "White could capture the rook if it were unprotected."
    text = "In this example, " + condition
    built = build_games([para(text), para("1.e4 e5 2.Nf3 Nc6", bold="*")])
    original = export_study(built)

    def ask(prompt):
        assert candidates(prompt) == {"0": [[1, "In this example, "], condition]}
        return drop_all(prompt)

    overlay = commentary.condense_commentary(built, ask, compact=True)
    game = apply(original, overlay["compact"])["games"][0]
    assert game["content"][0]["text"] == game["nodes"][0]["comment"] == condition


def test_dry_profile_applies_valid_decisions_and_keeps_malformed_or_missing_passages():
    retained = "I felt I could see him again."
    missing = "I was not delighted at the hotel."
    built = build_games([
        para("I was delighted to see him again."),
        para("1.e4 e5 2.Nf3 Nc6", bold="*"),
        para(f"{WATER} {retained}"),
        para(missing),
        para("3.Bb5 a6", bold="*"),
    ])
    original = export_study(built)

    def ask(prompt):
        if prompt.startswith("Edit for"):
            assert candidates(prompt)["1"] == [[1, retained]]
            assert candidates(prompt)["2"] == [[1, missing]]
            return '{"0":[1], "1":[99]}'
        return '{"0":[], "1":[1]}'

    overlay = commentary.condense_commentary(built, ask, compact=True)
    assert overlay["compact"]["stats"]["rejected"] == 2
    standard = apply(original, overlay)["games"][0]
    compact = apply(original, overlay["compact"])["games"][0]
    assert compact["nodes"][0]["comment"] == ""
    assert standard["content"][2:] == compact["content"][2:]
    assert standard["nodes"][1:] == compact["nodes"][1:]
    assert any(part.get("text") == retained for part in compact["content"])
    assert any(part.get("text") == missing for part in compact["content"])


@pytest.mark.parametrize("text", [
    "More accurate was 15.h5!, so as to meet 15...dxe4? with the crushing 16.h6!.",
    "The position is difficult because of the c4-square and ...b5-b4.",
    "Can the stronger side finish the task immediately?",
    "Même après 18...Qd2-c3!, les chances restent équilibrées.",
    "Even the crude:",
    "I thought it was inaccurate at the time, but the move is playable.",
    "But he would be over the worst.",
    "The author did not finish this thought...",
    "A prepared novelty – John Nunn’s suggestion, if I recall – and a pretty good one at that.",
    "Where hints are placed in guided practice sections.",
    "Please use all lines provided in the book.",
    "I felt the position was completely winning.",
    "The simplest way was Rh8.",
    "He lost the struggle for the centre and is paying the price.",
    "That means either adding another attacker, or removing the defender.",
    "The resulting ending is quite instructive.",
    "Chances are even; this is the main line of the Scotch Game.",
    "He will have to give away his extra material to secure a win.",
    "This recommendation was soon tried at the highest level.",
    "This proves to be premature.",
    "Understandable, but too bold.",
    "The most popular.",
    "The same point is illustrated in the next diagram.",
])


def test_notes_with_notation_tasks_or_connectives_are_locked(text):
    block = Block("text", 1, [Segment("text", text)])
    assert not commentary._passage(block).candidates
    assert not commentary._passage(block, previous=()).candidates


def test_page_reference_does_not_end_a_sentence():
    text = "From the memoirs of the champion, p. nine of the first edition."
    assert list(commentary._sentences(text)) == [(0, len(text))]
    text = "From the memoirs of the champion, p. IX of the first edition."
    assert list(commentary._sentences(text)) == [(0, len(text))]


def pdf():
    with fitz.open() as doc:
        page = doc.new_page()
        page.insert_text((72, 90), "1.e4 e5 2.Nf3 Nc6 3.Bb5 a6", fontname="hebo", fontsize=11)
        page.insert_text((72, 118), WATER, fontname="helv", fontsize=11)
        return {"file": ("sample.pdf", doc.tobytes(), "application/pdf")}


def test_opt_in_and_global_off_never_change_upload_or_call_the_model(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("The original PDF path must not use a model")

    monkeypatch.setattr(llm_service, "call_commentary", unexpected)
    monkeypatch.setattr(llm_service, "call_llm", unexpected)
    client = TestClient(app)
    monkeypatch.setattr(config, "LLM_CONDENSE_COMMENTARY", True)
    off = client.post("/api/analyze-pdf", files=pdf())
    monkeypatch.setattr(config, "LLM_CONDENSE_COMMENTARY", False)
    disabled = client.post("/api/analyze-pdf", files=pdf(), data={"condense": "true"})
    assert off.status_code == disabled.status_code == 200
    assert "X-Commentary-Job" not in off.headers and "X-Commentary-Job" not in disabled.headers
    assert off.json()["summary"]["llm_calls"] == disabled.json()["summary"]["llm_calls"] == 0


def test_upload_remains_available_during_commentary_then_delivers_overlay(monkeypatch):
    held = threading.Event()
    monkeypatch.setattr(config, "LLM_CONDENSE_COMMENTARY", True)
    monkeypatch.setattr(config, "USE_LOCAL_LLM", True)

    def ask(prompt, **kwargs):
        assert held.wait(5)
        return drop_all(prompt)

    monkeypatch.setattr(llm_service, "call_commentary", ask)
    client = TestClient(app)
    try:
        headers = {"origin": "http://localhost:5500"}
        response = client.post("/api/analyze-pdf", files=pdf(), data={"condense": "true"}, headers=headers)
        assert response.status_code == 200 and response.json()["games"]
        assert response.headers["access-control-expose-headers"] == "X-Commentary-Job"
        path = "/api/commentary/" + response.headers["X-Commentary-Job"]
        assert client.get(path).json() == {"state": "pending"}
        held.set()
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            job = client.get(path).json()
            if job["state"] != "pending":
                break
            time.sleep(0.01)
        assert job["state"] == "complete" and job["games"]["0"]["content"]
        assert WATER in json.dumps(response.json())
    finally:
        held.set()
