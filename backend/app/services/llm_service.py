from __future__ import annotations

import base64
import io
import json
import math
import re
import sqlite3
import threading
import time
from typing import List, Optional, Sequence

import requests
from PIL import Image

from app.core import config
from app.services.gemini_limits import GeminiLedger, GeminiLimiter, GeminiLimitError, request_key

_SQUARE_RE = re.compile(r"[a-h][1-8]")


class LLMError(Exception):
    pass


def _scrub(message: object) -> str:
    text = str(message)
    key = config.GEMINI_API_KEY
    if key:
        text = text.replace(key, "***")
    return text[:400]


def call_ollama(prompt: str, images: Optional[Sequence[bytes]] = None, *,
                timeout: int | None = None, max_output_tokens: int | None = None,
                output_schema: dict | None = None) -> str:
    payload = {
        "model": config.OLLAMA_MODEL,
        "prompt": prompt,
        "stream": False,
        "options": {"temperature": 0.0, "num_ctx": config.OLLAMA_NUM_CTX},
    }
    if images:
        payload["images"] = [base64.b64encode(img).decode("ascii") for img in images]
    if max_output_tokens is not None:
        payload["options"]["num_predict"] = max_output_tokens
    if output_schema is not None:
        payload["format"] = output_schema
    try:
        response = requests.post(
            f"{config.OLLAMA_BASE_URL}/api/generate", json=payload,
            timeout=timeout if timeout is not None else max(config.LLM_TIMEOUT_S, 600),
        )
        response.raise_for_status()
        answer = response.json()
        if not isinstance(answer, dict) or not isinstance(answer.get("response"), str):
            raise LLMError("Ollama returned an unreadable answer")
        return answer["response"].strip()
    except (requests.RequestException, ValueError) as exc:
        raise LLMError(f"Ollama ({config.OLLAMA_MODEL}) failed: {_scrub(exc)}") from exc


_gemini_client = None
_gemini_model_in_use: Optional[str] = None
_gemini_dead_models: set = set()
_gemini_discovered: Optional[List[str]] = None
_gemini_cooldown: dict = {}
_gemini_lock = threading.Lock()
_gemini_limiter = GeminiLimiter()

QUOTA_COOLDOWN_S = 120.0
OVERLOAD_COOLDOWN_S = 45.0

_FLASH_MODEL_RE = re.compile(r"^(?:models/)?(gemini-(\d+(?:\.\d+)?)-flash(-lite)?)$")


def _gemini_models() -> List[str]:
    models = [config.GEMINI_MODEL] + [m for m in config.GEMINI_FALLBACK_MODELS if m != config.GEMINI_MODEL]
    models += [m for m in _gemini_discovered or [] if m not in models]
    models = [m for m in models if m not in _gemini_dead_models]
    if _gemini_model_in_use in models and _gemini_model_in_use != config.GEMINI_MODEL:
        models.remove(_gemini_model_in_use)
        models.insert(int(config.GEMINI_MODEL in models), _gemini_model_in_use)
    now = time.monotonic()
    resting = [m for m in models if _gemini_cooldown.get(m, 0.0) > now]
    return [m for m in models if m not in resting] + resting


def _discover_gemini_models(client, ledger, limit: int = 3) -> List[str]:
    found = []
    try:
        attempt = ledger.start("models.list", "") if ledger else None
        try:
            response = client.models.list()
            models = list(response.page) if hasattr(response, "page") else list(response)
            while hasattr(response, "config") and response.config.get("page_token"):
                if ledger:
                    ledger.finish(attempt, "listed", json.dumps([m.name for m in models]))
                    attempt = ledger.start("models.list", "")
                models.extend(response.next_page())
        except Exception as exc:
            if attempt is not None:
                ledger.finish(attempt, "failed", _scrub(exc))
            raise
        if ledger:
            ledger.finish(attempt, "listed", json.dumps([m.name for m in models]))
        for model in models:
            if "generateContent" not in (getattr(model, "supported_actions", None) or []):
                continue
            match = _FLASH_MODEL_RE.match(getattr(model, "name", "") or "")
            if match:
                found.append((float(match.group(2)), match.group(3) is None, match.group(1)))
    except Exception as exc:
        print(f"Could not list Gemini models: {_scrub(exc)}")
        return []
    return [name for _version, _full, name in sorted(found, reverse=True)][:limit]


def _is_transient(exc: Exception) -> bool:
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    text = str(exc)
    return code in (500, 502, 503, 504) or any(marker in text for marker in ("UNAVAILABLE", "overloaded"))


def _is_out_of_quota(exc: Exception) -> bool:
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    return code == 429 or "RESOURCE_EXHAUSTED" in str(exc)


def _is_gone(exc: Exception) -> bool:
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    return code == 404 or "NOT_FOUND" in str(exc)


def call_gemini(prompt: str, images: Optional[Sequence[bytes]] = None, *,
                deadline_s: int | None = None, max_output_tokens: int | None = None,
                output_schema: dict | None = None) -> str:
    if not config.GEMINI_API_KEY:
        raise LLMError("GEMINI_API_KEY is not set")
    if config.GEMINI_MAX_REQUESTS and not config.GEMINI_RECORD_DB:
        raise LLMError("GEMINI_RECORD_DB is required when imposing a request ceiling")
    duration = deadline_s if deadline_s is not None else config.LLM_DEADLINE_S
    deadline = time.monotonic() + duration
    if not _gemini_lock.acquire(timeout=duration):
        raise LLMError("Gemini request expired while waiting for the shared queue")
    try:
        return _ask_gemini(prompt, images, deadline, max_output_tokens, output_schema)
    except (GeminiLimitError, sqlite3.Error) as exc:
        raise LLMError(_scrub(exc)) from exc
    finally:
        _gemini_lock.release()


def _estimate_input_tokens(prompt: str, images) -> int:
    tokens = len(prompt.encode()) + 256
    for data in images or ():
        with Image.open(io.BytesIO(data)) as image:
            tokens += 1_024 * math.ceil(image.width / 256) * math.ceil(image.height / 256)
    return tokens


def _ask_gemini(prompt, images, deadline, max_output_tokens, output_schema=None):
    global _gemini_client, _gemini_model_in_use, _gemini_discovered
    from google import genai
    from google.genai import types

    ledger = GeminiLedger(config.GEMINI_RECORD_DB, config.GEMINI_MAX_REQUESTS) if config.GEMINI_RECORD_DB else None
    schema_key = json.dumps(output_schema, sort_keys=True) if output_schema else ""
    key = request_key(schema_key + prompt, images, max_output_tokens) if ledger else ""
    json_reply = {"response_mime_type": "application/json", "response_json_schema": output_schema} if output_schema else {}
    if ledger:
        models = [config.GEMINI_MODEL, *config.GEMINI_FALLBACK_MODELS, *(_gemini_discovered or [])]
        cached = ledger.replay(key, models)
        if cached is not None:
            _gemini_model_in_use, text = cached
            return text.strip()

    if _gemini_client is None:
        _gemini_client = genai.Client(
            api_key=config.GEMINI_API_KEY,
            http_options=types.HttpOptions(
                timeout=config.LLM_TIMEOUT_S * 1000, retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )

    contents: list = [types.Part.from_bytes(data=img, mime_type="image/png") for img in images or []]
    contents.append(prompt)

    tokens = _estimate_input_tokens(prompt, images)
    last_error: Optional[Exception] = None
    tried: set = set()
    while True:
        model = next((m for m in _gemini_models() if m not in tried
                      and _gemini_cooldown.get(m, 0.0) <= time.monotonic()), None)
        if model is None:
            if _gemini_discovered is None and not any(
                _gemini_cooldown.get(m, 0.0) > time.monotonic() for m in _gemini_models()
            ) and time.monotonic() < deadline:
                _gemini_discovered = _discover_gemini_models(_gemini_client, ledger)
                if any(m not in tried for m in _gemini_models()):
                    continue
            break
        tried.add(model)
        for attempt in range(2):
            if time.monotonic() >= deadline:
                raise LLMError(f"Gemini gave no answer within the request deadline: {_scrub(last_error)}")
            try:
                _gemini_limiter.take(model, tokens, deadline)
            except GeminiLimitError as exc:
                last_error = exc
                break
            record = ledger.start(model, key) if ledger else None
            try:
                timeout = max(1, int(min(config.LLM_TIMEOUT_S, deadline - time.monotonic()) * 1000))
                response = _gemini_client.models.generate_content(
                    model=model,
                    contents=contents,
                    config=types.GenerateContentConfig(
                        temperature=0.0, max_output_tokens=max_output_tokens,
                        http_options=types.HttpOptions(timeout=timeout), **json_reply,
                    ),
                )
                answer = response.text or ""
            except Exception as exc:
                if ledger:
                    ledger.finish(record, "failed", _scrub(exc))
                last_error = exc
                if _is_gone(exc):
                    _gemini_dead_models.add(model)
                elif _is_out_of_quota(exc):
                    _gemini_cooldown[model] = time.monotonic() + QUOTA_COOLDOWN_S
                elif _is_transient(exc):
                    if attempt == 0:
                        time.sleep(2.0)
                        continue
                    _gemini_cooldown[model] = time.monotonic() + OVERLOAD_COOLDOWN_S
                print(f"Gemini model {model} failed: {type(exc).__name__}: {_scrub(exc)}")
                break
            if ledger:
                ledger.finish(record, "ok" if answer.strip() else "empty",
                              answer.replace(config.GEMINI_API_KEY, "***"))
            if answer.strip():
                _gemini_model_in_use = model
                return answer.strip()
            last_error = LLMError(f"Gemini ({model}) returned an empty answer")
            break
    if last_error is None:
        raise LLMError("All Gemini models are resting after quota or overload errors")
    raise LLMError(f"All Gemini models failed: {_scrub(last_error)}")


def call_llm(prompt: str, images: Optional[Sequence[bytes]] = None) -> str:
    if config.USE_LOCAL_LLM:
        return call_ollama(prompt, images)
    return call_gemini(prompt, images)


def call_commentary(prompt: str, *, output_schema: dict | None = None) -> str:
    if config.USE_LOCAL_LLM:
        return call_ollama(prompt, timeout=config.LLM_CONDENSE_TIMEOUT_S, max_output_tokens=384,
                           output_schema=output_schema)
    return call_gemini(prompt, deadline_s=config.LLM_CONDENSE_TIMEOUT_S, max_output_tokens=1_024,
                       output_schema=output_schema)


def llm_configured() -> bool:
    return bool(config.USE_LOCAL_LLM or config.GEMINI_API_KEY)


def backend_name() -> str:
    if config.USE_LOCAL_LLM:
        return f"ollama:{config.OLLAMA_MODEL}"
    return f"gemini:{_gemini_model_in_use or config.GEMINI_MODEL}"


TRANSCRIBE_PROMPT = """You are transcribing one scanned page of a chess book.
Write down the text of the page exactly as printed. Do not summarise, translate, correct, complete or comment. Never add a move or a word that is not printed.

Format:
- Reading order, as a reader would go through the page. Two columns of running text: the whole left column first, then the right column. A grid of diagrams that each have their own caption: go diagram by diagram, each diagram followed by its caption.
- One paragraph per line, paragraphs separated by an empty line. Join the lines of a paragraph and re-join words that are hyphenated at a line break.
- Wrap text printed in BOLD in **double asterisks**. Chess books print the moves actually played in bold and the analysis in normal weight, so be exact about this.
- Begin a heading or title line with "# ".
- Chess notation: write piece figurines as the letters K Q R B N (pawn moves have no letter), castling as O-O or O-O-O, and keep move numbers, dots, "x", "+", "#", "!", "?" and brackets exactly as printed, e.g. "14...Nxe4! 15.Qd3".
- Keep symbols that tell whose move it is (for example a white or black circle or square) as the characters ○ ● □ ■.
- Where a chess diagram is printed, write a line that contains only [DIAGRAM ymin xmin ymax xmax] at that point of the reading order, where the four integers are the bounding box of the board on the page, each from 0 to 1000 (0 = top / left edge, 1000 = bottom / right edge). Do not describe the diagram or its pieces.
- Leave out page numbers, running headers / footers and the coordinate letters and digits around a diagram.
- If the page has no text at all, output [EMPTY].

Output only the transcription."""


def transcribe_page(image_png: bytes) -> str:
    text = call_llm(TRANSCRIBE_PROMPT, images=[image_png])
    text = text.strip()
    if text.startswith("```"):
        lines = text.splitlines()[1:]
        if lines and lines[-1].startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return text


REPAIR_PROMPT = """A chess book prints the move "{token}" in this passage:

"{context}"

In the position where it belongs (FEN: {fen}) the move is not legal as printed, so it is a misprint or a reading error of one character.
Legal moves in that position: {legal}

Which single legal move did the book print? Answer with exactly one move from the list, written exactly as in the list. If you cannot tell with confidence, answer NONE."""


def _plausible_misprint(printed: str, candidate: str) -> bool:
    def parts(san: str):
        core = san.replace("x", "").replace("+", "").replace("#", "")
        piece = core[0] if core[:1] in "KQRBNO" else "P"
        squares = _SQUARE_RE.findall(core)
        return piece, (squares[-1] if squares else "")

    p_piece, p_dest = parts(printed)
    c_piece, c_dest = parts(candidate)
    if p_dest and p_dest == c_dest:
        return True
    if p_piece == c_piece and p_dest and c_dest:
        return p_dest[0] == c_dest[0] or p_dest[1] == c_dest[1]
    return False


def suggest_move_repair(fen: str, token: str, context: str, legal_sans: List[str]) -> Optional[str]:
    if not legal_sans:
        return None
    prompt = REPAIR_PROMPT.format(token=token, context=context, fen=fen, legal=", ".join(legal_sans))
    answer = call_llm(prompt).strip().strip("`*\"'. ")
    if not answer or answer.upper().startswith("NONE"):
        return None
    candidate = answer.split()[-1].strip("`*\"'. ")
    candidate = candidate.replace("0-0-0", "O-O-O").replace("0-0", "O-O")
    if candidate not in legal_sans:
        return None
    printed = re.sub(r"^\d+\s*\.+\s*", "", token).rstrip("!?")
    if not _plausible_misprint(printed, candidate):
        return None
    return candidate
