import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[3] / ".env")
load_dotenv(Path(__file__).resolve().parents[2] / ".env")


def _flag(name: str, default: str) -> bool:
    return os.getenv(name, default).strip().lower() in ("1", "true", "yes", "on")


def _models(name: str, default: str) -> list:
    return [m.strip() for m in os.getenv(name, default).split(",") if m.strip()]


MODEL_PATH = str(Path(__file__).resolve().parents[2] / "models" / "chess_piece_model.pth")
MAX_PAGES = 500
MIN_BOARD_CONFIDENCE = 0.85

USE_LOCAL_LLM = _flag("USE_LOCAL_LLM", "true")
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "gemma3:4b")
OLLAMA_NUM_CTX = int(os.getenv("OLLAMA_NUM_CTX", "8192"))

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
GEMINI_FALLBACK_MODELS = _models("GEMINI_FALLBACK_MODELS", "gemini-3.1-flash-lite")
GEMINI_RECORD_DB = os.getenv("GEMINI_RECORD_DB", "")
GEMINI_MAX_REQUESTS = int(os.getenv("GEMINI_MAX_REQUESTS", "0"))
LLM_TIMEOUT_S = int(os.getenv("LLM_TIMEOUT_S", "90"))
LLM_DEADLINE_S = int(os.getenv("LLM_DEADLINE_S", "240"))

LLM_VISION_TRANSCRIBE = _flag("LLM_VISION_TRANSCRIBE", "true")
LLM_MAX_VISION_PAGES = int(os.getenv("LLM_MAX_VISION_PAGES", "40"))
OLLAMA_VISION_TRANSCRIBE = _flag("OLLAMA_VISION_TRANSCRIBE", "false")
LLM_REPAIR_UNPLACED = _flag("LLM_REPAIR_UNPLACED", "true")
LLM_MAX_REPAIR_CALLS = int(os.getenv("LLM_MAX_REPAIR_CALLS", "12"))

LLM_CONDENSE_COMMENTARY = _flag("LLM_CONDENSE_COMMENTARY", "true")
LLM_CONDENSE_TIMEOUT_S = int(os.getenv("LLM_CONDENSE_TIMEOUT_S", "60"))
