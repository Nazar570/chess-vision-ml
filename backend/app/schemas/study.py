from __future__ import annotations

from typing import Any, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator


Continuity = Literal["full", "gap"]
ActiveColor = Literal["w", "b"]


class MainLineMove(BaseModel):
    san: str
    original: Optional[str] = None
    validated: bool = True
    repaired: bool = False
    comment: Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def _coerce_string(cls, data: Any) -> Any:
        if isinstance(data, str):
            return {"san": data, "original": data, "validated": True, "repaired": False, "comment": None}
        return data


class MainLine(BaseModel):
    moves: List[MainLineMove] = Field(default_factory=list)
    fen_confirmed: bool = False


class Variation(BaseModel):
    at_move_index: int = 0
    trigger_move: Optional[str] = None
    moves: List[str] = Field(default_factory=list)
    note: Optional[str] = None
    validated: bool = False


class StudyPosition(BaseModel):
    page: int
    diagramindex: int
    fen: str
    confidence: float
    annotation: Optional[str] = None
    relation: str = "new"
    chapter_title: Optional[str] = None

    moves: List[str] = Field(default_factory=list)

    main_line: MainLine = Field(default_factory=MainLine)
    variations: List[Variation] = Field(default_factory=list)
    continuity: Continuity = "full"
    gap_reason: Optional[str] = None
    active_color: Optional[ActiveColor] = None
    fen_confirmed: bool = False

    @model_validator(mode="before")
    @classmethod
    def _normalize_payload(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        payload = dict(data)

        raw_main = payload.get("main_line", None)
        legacy_moves = payload.get("moves") or []

        if isinstance(raw_main, list):
            payload["main_line"] = {
                "moves": raw_main,
                "fen_confirmed": bool(payload.get("fen_confirmed", False)),
            }
        elif raw_main is None:
            payload["main_line"] = {
                "moves": [
                    {"san": m, "original": m, "validated": True, "repaired": False}
                    if isinstance(m, str)
                    else m
                    for m in legacy_moves
                ],
                "fen_confirmed": bool(payload.get("fen_confirmed", False)),
            }
        elif isinstance(raw_main, dict):
            ml = dict(raw_main)
            if "fen_confirmed" not in ml:
                ml["fen_confirmed"] = bool(payload.get("fen_confirmed", False))
            payload["main_line"] = ml

        ml = payload.get("main_line") or {}
        ml_moves = ml.get("moves") if isinstance(ml, dict) else []

        if not payload.get("moves") and ml_moves:
            sans: List[str] = []
            for item in ml_moves:
                if isinstance(item, str):
                    sans.append(item)
                elif isinstance(item, dict) and item.get("san"):
                    sans.append(str(item["san"]))
            payload["moves"] = sans

        if isinstance(ml, dict) and "fen_confirmed" in ml:
            payload["fen_confirmed"] = bool(ml["fen_confirmed"])
        elif "fen_confirmed" in payload and isinstance(payload.get("main_line"), dict):
            payload["main_line"]["fen_confirmed"] = bool(payload["fen_confirmed"])

        continuity = payload.get("continuity", "full")
        if continuity not in ("full", "gap"):
            payload["continuity"] = "full"

        active = payload.get("active_color")
        if active not in ("w", "b", None):
            payload["active_color"] = None

        return payload

    @field_validator("variations", mode="before")
    @classmethod
    def _coerce_variations(cls, value: Any) -> Any:
        if value is None:
            return []
        return value


class NodeDiagram(BaseModel):
    page: int
    index: int
    source: str = "font"
    confidence: float = 1.0
    confirmed: bool = False
    role: str = "checkpoint"


class StudyNode(BaseModel):
    id: int
    parent: Optional[int] = None
    ply: int = 0
    move_number: Optional[int] = None
    color: Optional[ActiveColor] = None
    san: Optional[str] = None
    label: str = ""
    uci: Optional[str] = None
    from_square: Optional[str] = None
    to_square: Optional[str] = None
    fen: str
    is_main: bool = False
    is_null: bool = False
    nag: str = ""
    original: str = ""
    repaired: bool = False
    repair_source: Optional[str] = None
    page: int = 0
    children: List[int] = Field(default_factory=list)
    anchor: Optional[int] = None
    lead_in: str = ""
    comment: str = ""
    diagrams: List[NodeDiagram] = Field(default_factory=list)


class ContentSegment(BaseModel):
    type: Literal["text", "move", "unplaced", "diagram", "heading", "break"]
    text: str = ""
    node: Optional[int] = None
    reason: Optional[str] = None
    fen: Optional[str] = None
    active_color: Optional[ActiveColor] = None
    page: Optional[int] = None
    index: Optional[int] = None
    role: Optional[str] = None
    confirmed: Optional[bool] = None
    source: Optional[str] = None
    confidence: Optional[float] = None


class PageSegment(ContentSegment):
    game_id: Optional[int] = None
    content_index: Optional[int] = None


class BookPage(BaseModel):
    page: int
    content: List[PageSegment] = Field(default_factory=list)


class ContentsEntry(BaseModel):
    title: str
    page: int
    level: int = 1
    group: bool = False


class UnresolvedMove(BaseModel):
    text: str
    page: int = 0
    reason: Optional[str] = None
    context: str = ""


class GameStats(BaseModel):
    moves_in_text: int = 0
    moves_placed: int = 0
    unplaced: int = 0
    main_moves: int = 0
    variation_moves: int = 0
    repaired: int = 0
    diagrams: int = 0
    diagrams_confirmed: int = 0


class StudyGame(BaseModel):
    id: int
    kind: Literal["game", "fragment", "position"] = "game"
    title: str = ""
    subtitle: str = ""
    start_page: int = 0
    end_page: int = 0
    start_fen: str
    start_source: Literal["initial", "diagram"] = "initial"
    side_to_move_known: bool = True
    result: Optional[str] = None
    continuity: Continuity = "full"
    gap_reason: Optional[str] = None
    root: int = 0
    main_line: List[int] = Field(default_factory=list)
    nodes: List[StudyNode] = Field(default_factory=list)
    content: List[ContentSegment] = Field(default_factory=list)
    unresolved: List[UnresolvedMove] = Field(default_factory=list)
    stats: GameStats = Field(default_factory=GameStats)


class StudySummary(BaseModel):
    pages: int = 0
    games: int = 0
    positions: int = 0
    moves_in_text: int = 0
    moves_placed: int = 0
    unplaced: int = 0
    main_moves: int = 0
    variation_moves: int = 0
    repaired: int = 0
    diagrams: int = 0
    diagrams_confirmed: int = 0
    illustrations: int = 0
    main_line_in_bold: bool = True
    orphan_moves: List[UnresolvedMove] = Field(default_factory=list)
    pages_without_text: List[int] = Field(default_factory=list)
    pages_transcribed: List[int] = Field(default_factory=list)
    pages_ocr_layer: List[int] = Field(default_factory=list)
    llm_backend: Optional[str] = None
    llm_calls: int = 0
    warnings: List[str] = Field(default_factory=list)
    elapsed_s: float = 0.0


class StudyResponse(BaseModel):
    source_id: Optional[str] = None
    title: Optional[str] = None
    outline: List[ContentsEntry] = Field(default_factory=list)
    book_pages: List[BookPage] = Field(default_factory=list)
    games: List[StudyGame] = Field(default_factory=list)
    positions: List[StudyPosition] = Field(default_factory=list)
    summary: Optional[StudySummary] = None
