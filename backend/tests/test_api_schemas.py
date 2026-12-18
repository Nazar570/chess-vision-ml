from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app
from app.schemas.study import StudyPosition, StudyResponse


client = TestClient(app)


def _sample_pipeline_result():
    return {
        "positions": [
            {
                "page": 1,
                "diagramindex": 1,
                "fen": "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 1",
                "confidence": 0.95,
                "annotation": "White opens with the king's pawn.",
                "relation": "new",
                "chapter_title": "Open Games",
                "moves": ["e4"],
                "main_line": {
                    "moves": [
                        {
                            "san": "e4",
                            "original": "e4",
                            "validated": True,
                            "repaired": False,
                        }
                    ],
                    "fen_confirmed": True,
                },
                "variations": [
                    {
                        "at_move_index": 0,
                        "trigger_move": "d4",
                        "moves": ["d4", "d5"],
                        "note": "Queen pawn alternative",
                        "validated": False,
                    }
                ],
                "continuity": "full",
                "gap_reason": None,
                "active_color": "b",
                "fen_confirmed": True,
            }
        ]
    }


def test_study_position_schema_accepts_full_payload():
    pos = StudyPosition.model_validate(_sample_pipeline_result()["positions"][0])
    assert pos.main_line.fen_confirmed is True
    assert pos.main_line.moves[0].san == "e4"
    assert pos.moves == ["e4"]
    assert pos.active_color == "b"
    assert pos.continuity == "full"
    assert pos.variations[0].trigger_move == "d4"
    assert pos.variations[0].at_move_index == 0


def test_study_position_legacy_moves_only_builds_main_line():
    pos = StudyPosition.model_validate({
        "page": 2,
        "diagramindex": 1,
        "fen": "8/8/8/8/8/8/4k3/4K3 w - - 0 1",
        "confidence": 0.9,
        "moves": ["e4", "e5"],
    })
    assert [m.san for m in pos.main_line.moves] == ["e4", "e5"]
    assert pos.moves == ["e4", "e5"]


def test_study_position_legacy_main_line_list_wraps():
    pos = StudyPosition.model_validate({
        "page": 3,
        "diagramindex": 1,
        "fen": "8/8/8/8/8/8/4k3/4K3 w - - 0 1",
        "confidence": 0.9,
        "main_line": [
            {"san": "Nf3", "original": "Nff3", "validated": True, "repaired": True}
        ],
        "fen_confirmed": True,
    })
    assert isinstance(pos.main_line.moves, list)
    assert pos.main_line.fen_confirmed is True
    assert pos.moves == ["Nf3"]
    assert pos.fen_confirmed is True


def test_study_response_round_trip():
    response = StudyResponse.model_validate(_sample_pipeline_result())
    dumped = response.model_dump()
    assert dumped["positions"][0]["continuity"] == "full"
    assert dumped["positions"][0]["main_line"]["fen_confirmed"] is True


def test_analyze_pdf_rejects_non_pdf():
    resp = client.post(
        "/api/analyze-pdf",
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert resp.status_code == 400


def test_analyze_pdf_returns_study_response_schema():
    with patch(
        "app.api.routes.process_pdf_to_study",
        return_value=_sample_pipeline_result(),
    ) as mock_proc:
        resp = client.post(
            "/api/analyze-pdf",
            files={"file": ("book.pdf", b"%PDF-1.4 fake", "application/pdf")},
        )

    assert resp.status_code == 200
    mock_proc.assert_called_once()
    body = resp.json()
    parsed = StudyResponse.model_validate(body)
    assert len(parsed.positions) == 1
    assert parsed.positions[0].fen_confirmed is True
    assert parsed.positions[0].variations[0].moves == ["d4", "d5"]


def test_analyze_pdf_uses_threadpool_offload():
    from app.api.routes import run_in_threadpool

    with patch(
        "app.api.routes.run_in_threadpool",
        wraps=run_in_threadpool,
    ) as mock_pool, patch("app.api.routes.process_pdf_to_study", return_value=_sample_pipeline_result()) as pipeline:
        resp = client.post(
            "/api/analyze-pdf",
            files={"file": ("book.pdf", b"%PDF-1.4 fake", "application/pdf")},
        )

    assert resp.status_code == 200
    upload, build = mock_pool.await_args_list
    assert upload.args[0].__name__ == "save_upload"
    assert build.args[0] is pipeline
    pipeline.assert_called_once_with(build.args[1])


def _upload(pdf_bytes: bytes, name: str = "book.pdf"):
    return client.post("/api/analyze-pdf", files={"file": (name, pdf_bytes, "application/pdf")})


def _small_book() -> bytes:
    import fitz

    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 90), "1.e4 e5 2.Nf3 Nc6 3.Bb5 a6", fontname="hebo", fontsize=11)
    page.insert_text((72, 118), "The Ruy Lopez. Instead 3...Nf6 4.O-O is the Berlin.", fontname="helv", fontsize=11)
    page.insert_text((72, 146), "4.Ba4 Nf6", fontname="hebo", fontsize=11)
    return doc.tobytes()


def test_upload_returns_playable_game_tree():
    with patch("app.services.pipeline_service.detect_vision_diagrams", return_value=[]):
        resp = _upload(_small_book())

    assert resp.status_code == 200
    parsed = StudyResponse.model_validate(resp.json())
    game = parsed.games[0]
    nodes = {n.id: n for n in game.nodes}
    assert [nodes[i].san for i in game.main_line] == ["e4", "e5", "Nf3", "Nc6", "Bb5", "a6", "Ba4", "Nf6"]
    side = [n for n in game.nodes if not n.is_main]
    assert [n.label for n in side] == ["3...Nf6", "4.O-O"]
    assert nodes[side[0].parent].label == "3.Bb5" and side[0].lead_in == "Instead"
    assert all(n.fen for n in game.nodes)
    assert parsed.summary.llm_calls == 0 and parsed.summary.unplaced == 0


def test_upload_name_is_never_used_as_a_path(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    seen = {}

    def fake(path):
        seen["path"] = path
        return {"games": [], "positions": [], "summary": None}

    with patch("app.api.routes.process_pdf_to_study", side_effect=fake):
        resp = _upload(b"%PDF-1.4 fake", name="../../evil.pdf")

    assert resp.status_code == 200
    import os

    assert os.path.dirname(os.path.abspath(seen["path"])) == str(tmp_path / "temp")
    assert os.path.basename(seen["path"]).startswith("upload_") and "evil" not in os.path.basename(seen["path"])
    assert not (tmp_path.parent / "evil.pdf").exists()
    assert list((tmp_path / "temp").iterdir()) == []


def test_unreadable_pdf_is_a_client_error(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    resp = _upload(b"this is not a pdf at all")
    assert resp.status_code == 422
    assert "PDF" in resp.json()["detail"]
    assert list((tmp_path / "temp").iterdir()) == []
