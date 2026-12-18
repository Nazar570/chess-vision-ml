import sys
import types

import pytest

from app.core import config
from app.services import llm_service
from app.services.llm_service import LLMError, _plausible_misprint, suggest_move_repair, transcribe_page

LEGAL = ["Re1", "Qe2", "d3", "Nc3", "Bxc6", "h3"]
FEN = "r1bqk2r/1pppbppp/p1n2n2/4p3/B3P3/5N2/PPPP1PPP/RNBQ1RK1 w kq - 4 6"


def answer(monkeypatch, text):
    monkeypatch.setattr(llm_service, "call_llm", lambda prompt, images=None: text)


@pytest.mark.parametrize("printed,candidate,ok", [
    ("Re2", "Re1", True),
    ("Re2", "Qe2", True),
    ("Rxe1", "Re1", True),
    ("Re2", "d3", False),
    ("Re2", "Nc3", False),
    ("Qh5", "Re1", False),
])


def test_plausible_misprint(printed, candidate, ok):
    assert _plausible_misprint(printed, candidate) is ok


def test_repair_accepts_a_legal_near_miss(monkeypatch):
    answer(monkeypatch, "Re1")
    assert suggest_move_repair(FEN, "6.Re2", "5.O-O Be7 6.Re2 b5", LEGAL) == "Re1"
    answer(monkeypatch, "The move is **Re1**.")
    assert suggest_move_repair(FEN, "6.Re2", "", LEGAL) == "Re1"


@pytest.mark.parametrize("reply", ["NONE", "", "Rd4", "d3", "I think 6.Nc3 was meant", "none - unclear"])
def test_repair_rejects_illegal_unrelated_or_unsure_answers(monkeypatch, reply):
    answer(monkeypatch, reply)
    assert suggest_move_repair(FEN, "6.Re2", "5.O-O Be7 6.Re2 b5", LEGAL) is None


def test_repair_prompt_contains_position_and_legal_moves(monkeypatch):
    seen = {}

    def fake(prompt, images=None):
        seen["prompt"] = prompt
        return "NONE"

    monkeypatch.setattr(llm_service, "call_llm", fake)
    suggest_move_repair(FEN, "6.Re2", "5.O-O Be7 6.Re2 b5", LEGAL)
    assert FEN in seen["prompt"] and "6.Re2" in seen["prompt"] and "Re1, Qe2" in seen["prompt"]
    assert suggest_move_repair(FEN, "6.Re2", "", []) is None


def test_transcription_strips_code_fences_and_sends_the_image(monkeypatch):
    seen = {}

    def fake(prompt, images=None):
        seen["images"] = images
        return "```markdown\n**1.e4 e5**\n\n[DIAGRAM 1 2 3 4]\n```"

    monkeypatch.setattr(llm_service, "call_llm", fake)
    assert transcribe_page(b"png-bytes") == "**1.e4 e5**\n\n[DIAGRAM 1 2 3 4]"
    assert seen["images"] == [b"png-bytes"]


def test_transcription_prompt_forbids_invention():
    prompt = llm_service.TRANSCRIBE_PROMPT
    assert "Never add a move or a word that is not printed" in prompt
    assert "**double asterisks**" in prompt and "[DIAGRAM ymin xmin ymax xmax]" in prompt


def test_backend_follows_use_local_llm(monkeypatch):
    monkeypatch.setattr(llm_service, "call_ollama", lambda prompt, images=None: "ollama")
    monkeypatch.setattr(llm_service, "call_gemini", lambda prompt, images=None: "gemini")

    monkeypatch.setattr(config, "USE_LOCAL_LLM", True)
    monkeypatch.setattr(config, "OLLAMA_MODEL", "gemma3:4b")
    assert llm_service.call_llm("x") == "ollama"
    assert llm_service.backend_name() == "ollama:gemma3:4b"
    assert llm_service.llm_configured() is True

    monkeypatch.setattr(config, "USE_LOCAL_LLM", False)
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    assert llm_service.llm_configured() is False
    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-key")
    assert llm_service.call_llm("x") == "gemini"
    assert llm_service.backend_name().startswith("gemini:")


def test_ollama_request_carries_images_and_context_size(monkeypatch):
    captured = {}

    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {"response": " ok "}

    def fake_post(url, json=None, timeout=None):
        captured.update(url=url, json=json)
        return Response()

    monkeypatch.setattr(llm_service.requests, "post", fake_post)
    assert llm_service.call_ollama("hello", images=[b"abc"]) == "ok"
    assert captured["url"].endswith("/api/generate")
    assert captured["json"]["options"] == {"temperature": 0.0, "num_ctx": config.OLLAMA_NUM_CTX}
    assert captured["json"]["images"] == ["YWJj"]


def test_ollama_failure_is_an_llm_error(monkeypatch):
    def boom(*args, **kwargs):
        raise llm_service.requests.ConnectionError("connection refused")

    monkeypatch.setattr(llm_service.requests, "post", boom)
    with pytest.raises(LLMError):
        llm_service.call_ollama("hello")


class _FakeGemini:
    def __init__(self, script, listed=()):
        self.script = script
        self.listed = listed
        self.calls = []
        self.configs = []
        self.list_calls = 0
        self.models = self

    def list(self):
        self.list_calls += 1
        return [
            types.SimpleNamespace(name=f"models/{name}", supported_actions=actions)
            for name, actions in self.listed
        ]

    def generate_content(self, model, contents, config):
        self.calls.append(model)
        self.configs.append(config)
        outcome = self.script[model].pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return types.SimpleNamespace(text=outcome)


@pytest.fixture
def gemini(monkeypatch):
    def install(script, listed=()):
        client = _FakeGemini(script, listed)
        monkeypatch.setattr(config, "USE_LOCAL_LLM", False)
        monkeypatch.setattr(config, "GEMINI_API_KEY", "SECRET-KEY-123")
        monkeypatch.setattr(config, "GEMINI_MODEL", "model-a")
        monkeypatch.setattr(config, "GEMINI_FALLBACK_MODELS", ["model-b"])
        monkeypatch.setattr(llm_service, "_gemini_client", client)
        monkeypatch.setattr(llm_service, "_gemini_model_in_use", None)
        monkeypatch.setattr(llm_service, "_gemini_dead_models", set())
        monkeypatch.setattr(llm_service, "_gemini_discovered", None)
        monkeypatch.setattr(llm_service, "_gemini_cooldown", {})
        monkeypatch.setattr(config, "GEMINI_RECORD_DB", "")
        monkeypatch.setattr(config, "GEMINI_MAX_REQUESTS", 0)
        now = [0.0]
        monkeypatch.setattr(llm_service.time, "monotonic", lambda: now[0])
        monkeypatch.setattr(llm_service, "_gemini_limiter", llm_service.GeminiLimiter(
            lambda: llm_service.time.monotonic(),
            lambda seconds: now.__setitem__(0, now[0] + seconds),
        ))
        monkeypatch.setattr(llm_service.time, "sleep", lambda s: None)
        return client

    if "google.genai" not in sys.modules:
        pytest.importorskip("google.genai")
    return install


def test_gemini_retries_while_overloaded(gemini):
    client = gemini({"model-a": [RuntimeError("503 UNAVAILABLE"), "fine"], "model-b": []})
    assert llm_service.call_gemini("x") == "fine"
    assert client.calls == ["model-a", "model-a"]


def test_gemini_commentary_reply_follows_the_json_schema(gemini):
    client = gemini({"model-a": ['{"0": []}', "plain"], "model-b": []})
    schema = {"type": "object", "properties": {"0": {"type": "array", "items": {"enum": [1]}}}}

    assert llm_service.call_commentary("x", output_schema=schema) == '{"0": []}'
    assert llm_service.call_gemini("y") == "plain"
    assert client.configs[0].response_mime_type == "application/json"
    assert client.configs[0].response_json_schema == schema
    assert client.configs[1].response_mime_type is None


def test_gemini_falls_back_to_the_next_model_and_remembers_it(gemini):
    client = gemini({"model-a": [RuntimeError("404 NOT_FOUND model-a")], "model-b": ["from b", "again b"]})
    assert llm_service.call_gemini("x") == "from b"
    assert llm_service.backend_name() == "gemini:model-b"
    assert llm_service.call_gemini("x") == "again b"
    assert client.calls == ["model-a", "model-b", "model-b"]


def test_gemini_asks_the_api_for_models_when_the_configured_ones_are_retired(gemini):
    generate, speech = ["generateContent"], ["generateSpeech"]
    client = gemini(
        {
            "model-a": [RuntimeError("404 NOT_FOUND. This model is no longer available")],
            "model-b": [RuntimeError("404 NOT_FOUND. This model is no longer available")],
            "gemini-3.5-flash": ["from 3.5", "again"],
        },
        listed=[
            ("gemini-2.5-flash", generate), ("gemini-3.5-flash-lite", generate), ("gemini-3.5-flash", generate),
            ("gemini-3.5-flash-tts", speech), ("gemini-3-pro-image", generate), ("lyria-3.5", generate),
        ],
    )
    assert llm_service.call_gemini("x") == "from 3.5"
    assert llm_service.backend_name() == "gemini:gemini-3.5-flash"
    assert llm_service.call_gemini("x") == "again"
    assert client.calls == ["model-a", "model-b", "gemini-3.5-flash", "gemini-3.5-flash"]
    assert client.list_calls == 1


def test_gemini_timeout_moves_on_instead_of_repeating_the_request(gemini):
    client = gemini({"model-a": [TimeoutError("The read operation timed out")], "model-b": ["from b"]})
    assert llm_service.call_gemini("x") == "from b"
    assert client.calls == ["model-a", "model-b"]


def test_gemini_model_out_of_quota_is_not_retried_and_rests(gemini):
    quota = RuntimeError("429 RESOURCE_EXHAUSTED. You exceeded your current quota")
    client = gemini({"model-a": [quota, "a is back"], "model-b": ["from b", "b again"]})
    assert llm_service.call_gemini("x") == "from b"
    assert client.calls == ["model-a", "model-b"]

    llm_service._gemini_model_in_use = None
    assert llm_service.call_gemini("x") == "b again"
    assert client.calls == ["model-a", "model-b", "model-b"]


def test_gemini_overloaded_model_is_retried_once_then_rests(gemini):
    busy = RuntimeError("503 UNAVAILABLE. This model is currently experiencing high demand")
    client = gemini({"model-a": [busy, busy, "unused"], "model-b": ["from b"]})
    assert llm_service.call_gemini("x") == "from b"
    assert client.calls == ["model-a", "model-a", "model-b"]
    assert "model-a" in llm_service._gemini_cooldown


def test_gemini_call_has_an_overall_deadline(gemini, monkeypatch):
    client = gemini({"model-a": [RuntimeError("503 UNAVAILABLE")] * 2, "model-b": ["too late"]})
    now = [0.0]
    monkeypatch.setattr(llm_service.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(llm_service.time, "sleep", lambda s: now.__setitem__(0, now[0] + 500.0))
    with pytest.raises(LLMError, match="no answer within"):
        llm_service.call_gemini("x")
    assert client.calls == ["model-a"]


def test_gemini_error_never_contains_the_key(gemini, capsys):
    gemini({
        "model-a": [RuntimeError("bad request for key=SECRET-KEY-123")],
        "model-b": [RuntimeError("denied: SECRET-KEY-123")],
    })
    with pytest.raises(LLMError) as err:
        llm_service.call_gemini("x")
    assert "SECRET-KEY-123" not in str(err.value)
    assert "SECRET-KEY-123" not in capsys.readouterr().out


def test_gemini_without_key_fails_cleanly(monkeypatch):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    with pytest.raises(LLMError):
        llm_service.call_gemini("x")


def test_fake_clock_quotas_are_separate_and_retries_count(gemini, monkeypatch):
    primary = "gemini-3.5-flash-lite"
    fallback = "gemini-3.1-flash-lite"
    now = [0.0]
    limiter = llm_service.GeminiLimiter(lambda: now[0], lambda seconds: now.__setitem__(0, now[0] + seconds))
    limiter.take(primary, 150_000, 120)
    limiter.take(fallback, 150_000, 120)
    assert now[0] == 0
    limiter.take(primary, 80_000, 120)
    assert now[0] == 60
    now[0] = 0
    client = gemini({primary: [RuntimeError("503 UNAVAILABLE"), RuntimeError("429 RESOURCE_EXHAUSTED")],
                     fallback: ["accepted"]})
    monkeypatch.setattr(config, "GEMINI_MODEL", primary)
    monkeypatch.setattr(config, "GEMINI_FALLBACK_MODELS", [fallback])
    limiter = llm_service.GeminiLimiter(lambda: now[0], lambda seconds: now.__setitem__(0, now[0] + seconds))
    monkeypatch.setattr(llm_service, "_gemini_limiter", limiter)
    monkeypatch.setattr(llm_service.time, "monotonic", lambda: now[0])
    assert llm_service.call_gemini("x") == "accepted"
    assert client.calls == [primary, primary, fallback]
    assert [t for t, _ in limiter.history[primary]] == [0, 5.2]
    assert [t for t, _ in limiter.history[fallback]] == [5.2]
    assert llm_service._gemini_cooldown[primary] > now[0]
    now[0] = llm_service._gemini_cooldown[primary]
    client.script[primary].append("primary recovered")
    assert llm_service.call_gemini("next") == "primary recovered"


def test_rate_limiter_stays_below_rpm_ceiling():
    now = [0.0]
    limiter = llm_service.GeminiLimiter(lambda: now[0], lambda seconds: now.__setitem__(0, now[0] + seconds))
    starts = []
    for _ in range(32):
        limiter.take("model", 100, 250)
        starts.append(now[0])
    assert max(sum(0 <= start - anchor < 60 for start in starts) for anchor in starts) == 12


def test_gemini_records_failed_attempts_and_replays_before_ceiling(gemini, monkeypatch, tmp_path):
    import sqlite3

    client = gemini({"model-a": [RuntimeError("429 RESOURCE_EXHAUSTED")], "model-b": ["  recorded  "]})
    db = tmp_path / "attempts.db"
    monkeypatch.setattr(config, "GEMINI_RECORD_DB", str(db))
    monkeypatch.setattr(config, "GEMINI_MAX_REQUESTS", 2)
    assert llm_service.call_gemini("x") == "recorded"
    llm_service._gemini_model_in_use = None
    assert llm_service.call_gemini("x") == "recorded"
    monkeypatch.setattr(config, "GEMINI_FALLBACK_MODELS", [])
    assert llm_service.call_gemini("x") == "recorded"
    monkeypatch.setattr(config, "GEMINI_FALLBACK_MODELS", ["model-b"])
    with pytest.raises(LLMError, match="request ceiling"):
        llm_service.call_gemini("different")
    assert client.calls == ["model-a", "model-b"]
    with sqlite3.connect(db) as ledger:
        assert ledger.execute("SELECT model, status FROM gemini_requests ORDER BY id").fetchall() == [
            ("model-a", "failed"), ("model-b", "ok"),
        ]
