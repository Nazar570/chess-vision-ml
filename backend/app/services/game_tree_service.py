from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import chess

from app.services.book_layout_service import DiagramElement, Element, Paragraph
from app.services.chess_validation_service import repair_candidates, board_from_placement, repair_move
from app.services.notation_service import MarkToken, MoveToken, parse_lan, tokenize

RepairHook = Callable[[str, str, str, List[str]], Optional[str]]

_PIECE_TYPES = {"K": chess.KING, "Q": chess.QUEEN, "R": chess.ROOK, "B": chess.BISHOP, "N": chess.KNIGHT}
_SHORT_PAWN_CAPTURE_RE = re.compile(r"^([a-h])x([a-h])$")
_PROMOTION_NO_EQUALS_RE = re.compile(r"^(.*[a-h][18])([QRBN])$")
_EN_PASSANT_RE = re.compile(r"^([a-h])x([a-h])([36])$")
_SENTENCE_END_RE = re.compile(r"[.!?][\"')\]\u201d\u2019]?(?:\s+|$)")
_FULL_STOP_RE = re.compile(r"[.!?][\"')\]\u201d\u2019]*$")
_ABBREVIATION_RE = re.compile(r"\b(?:e\.g|i\.e|cf|etc|vs|viz|resp|approx|No|St|Dr|Mr|Mrs|Ms)\.$", re.IGNORECASE)

_NEXT_WHITE_MOVE_RE = re.compile(r"\s*(\d{1,3})\s?\.(?!\s?\.)")

FOREIGN_DIAGRAM_SQUARES = 6

MAX_PENDING_DIAGRAMS = 3
MAX_REPAIR_LOOKAHEAD = 48
UNREAD_REASON = "the paragraph with this move could not be analysed"


@dataclass(eq=False)
class Node:
    id: int
    parent: Optional["Node"]
    board: chess.Board
    ply: int
    move: Optional[chess.Move] = None
    san: str = ""
    is_main: bool = False
    is_null: bool = False
    original: str = ""
    suffix: str = ""
    repaired: bool = False
    repair_source: Optional[str] = None
    page: int = 0
    children: List["Node"] = field(default_factory=list)
    anchor: Optional["Node"] = None
    lead_in: str = ""
    comment: str = ""
    diagrams: List[dict] = field(default_factory=list)
    side_note_source: Optional[Tuple[List["Segment"], int]] = field(default=None, repr=False)

    @property
    def move_number(self) -> int:
        return self.ply // 2

    @property
    def color(self) -> str:
        return "w" if self.ply % 2 == 0 else "b"

    @property
    def label(self) -> str:
        if self.parent is None:
            return ""
        dots = "." if self.color == "w" else "..."
        return f"{self.move_number}{dots}{self.san}"

    def ancestors(self):
        node = self.parent
        while node is not None:
            yield node
            node = node.parent


@dataclass
class Segment:
    kind: str
    text: str
    node: Optional[Node] = None
    reason: Optional[str] = None
    source_text: Optional[str] = None


@dataclass
class DiagramRecord:
    element: DiagramElement
    game: Optional["Game"] = None
    node: Optional[Node] = None
    role: str = "unlinked"


@dataclass
class Block:
    kind: str
    page: int
    segments: List[Segment] = field(default_factory=list)
    paragraph: Optional[Paragraph] = None
    diagram: Optional[DiagramRecord] = None
    has_moves: bool = False
    offset: int = 0


@dataclass(eq=False)
class Game:
    index: int
    root: Node
    kind: str = "game"
    title: str = ""
    subtitle: str = ""
    titled: bool = False
    start_page: int = 0
    end_page: int = 0
    result: Optional[str] = None
    closed: bool = False
    continuity: str = "full"
    gap_reason: Optional[str] = None
    order: int = 0
    loose_main: bool = False
    turn_known: bool = True
    nodes: List[Node] = field(default_factory=list)
    blocks: List[Block] = field(default_factory=list)
    unresolved: List[dict] = field(default_factory=list)
    main_tip: Optional[Node] = None
    cur: Optional[Node] = None
    tokens_total: int = 0

    def __post_init__(self):
        self.nodes = [self.root]
        self.main_tip = self.root
        self.cur = self.root

    @property
    def main_line(self) -> List[Node]:
        line, node = [], self.root
        while True:
            nxt = next((c for c in node.children if c.is_main), None)
            if nxt is None:
                return line
            line.append(nxt)
            node = nxt


@dataclass
class BuildResult:
    games: List[Game]
    diagrams: List[DiagramRecord]
    orphan_moves: List[dict]
    bold_mode: bool
    failed_pages: List[int] = field(default_factory=list)


@dataclass
class _Pending:
    record: DiagramRecord
    order: int
    pre: List[Tuple[Paragraph, bool]] = field(default_factory=list)
    captions: List[Paragraph] = field(default_factory=list)
    captions_closed: bool = False
    host_game: Optional[Game] = None
    stale: bool = False


@dataclass
class _Flow:
    adj_end: Optional[int] = None
    prev_color: Optional[str] = None
    prev_placed: Optional[bool] = None
    prev_main: bool = False
    prev_bold: bool = False


def _number_leading_reply(text: str, tokens: Sequence[object], last: Optional[Node]) -> None:
    first = next((t for t in tokens if isinstance(t, MoveToken)), None)
    if first is None or first.numbered or first.color == "w" or text[: first.start].strip():
        return
    following = _NEXT_WHITE_MOVE_RE.match(text, first.end)
    if following is None or int(following.group(1)) < 2:
        return
    number = int(following.group(1)) - 1
    followed_by_move = any(
        isinstance(t, MoveToken) and t.start == following.start(1) and t.numbered and t.color == "w" for t in tokens
    )
    answers_last = last is not None and last.color == "w" and last.move_number == number
    if followed_by_move or answers_last:
        first.number, first.color = number, "b"


def _root_ply(board: chess.Board) -> int:
    return 2 * board.fullmove_number - (1 if board.turn == chess.WHITE else 0)


def _token_ply(tok: MoveToken) -> Optional[int]:
    if tok.number is None:
        return None
    return 2 * tok.number + (1 if tok.color == "b" else 0)


def parse_token_move(board: chess.Board, tok: MoveToken) -> Optional[chess.Move]:
    if tok.color is not None and board.turn != (chess.WHITE if tok.color == "w" else chess.BLACK):
        return None
    san = tok.san

    lan = parse_lan(san)
    if lan:
        piece, frm, to, promo = lan
        from_sq, to_sq = chess.parse_square(frm), chess.parse_square(to)
        if board.piece_type_at(from_sq) != _PIECE_TYPES.get(piece, chess.PAWN):
            return None
        matches = [
            m for m in board.legal_moves
            if m.from_square == from_sq and m.to_square == to_sq
            and (m.promotion is None or m.promotion == _PIECE_TYPES.get(promo or "Q"))
        ]
        return matches[0] if len(matches) == 1 else None

    short = _SHORT_PAWN_CAPTURE_RE.match(san)
    if short:
        f_from = chess.FILE_NAMES.index(short.group(1))
        f_to = chess.FILE_NAMES.index(short.group(2))
        matches = [
            m for m in board.legal_moves
            if board.piece_type_at(m.from_square) == chess.PAWN
            and chess.square_file(m.from_square) == f_from
            and chess.square_file(m.to_square) == f_to
            and board.is_capture(m)
            and m.promotion in (None, chess.QUEEN)
        ]
        return matches[0] if len(matches) == 1 else None

    promo = _PROMOTION_NO_EQUALS_RE.match(san)
    if promo:
        san = f"{promo.group(1)}={promo.group(2)}"
    try:
        return board.parse_san(san)
    except ValueError:
        return None


def _en_passant_first_move(board: chess.Board, tok: MoveToken) -> Optional[chess.Move]:
    m = _EN_PASSANT_RE.match(tok.san)
    if not m:
        return None
    if tok.color is not None and board.turn != (chess.WHITE if tok.color == "w" else chess.BLACK):
        return None
    target = chess.parse_square(m.group(2) + m.group(3))
    trial = board.copy(stack=False)
    trial.ep_square = target
    try:
        move = trial.parse_san(tok.san)
    except ValueError:
        return None
    return move if trial.is_en_passant(move) else None


def _expand_placement(placement: str) -> str:
    out = []
    for ch in placement.split()[0]:
        if ch.isdigit():
            out.append("." * int(ch))
        elif ch != "/":
            out.append(ch)
    return "".join(out)


def placement_distance(a: str, b: str) -> int:
    ea, eb = _expand_placement(a), _expand_placement(b)
    if len(ea) != 64 or len(eb) != 64:
        return 64
    return sum(1 for x, y in zip(ea, eb) if x != y)


def _is_foreign(placement: str, others: Sequence[str]) -> bool:
    pieces = sum(1 for ch in placement if ch.isalpha())
    tolerance = min(FOREIGN_DIAGRAM_SQUARES, max(2, pieces // 4))
    return all(placement_distance(placement, other) > tolerance for other in others)


_CAPTION_NUMBER_RE = re.compile(
    r"^\W*(\d{1,4})\b(?!\s*\.{0,3}\s*(?:[KQRBN]?[a-h]?[1-8]?x?[a-h][1-8]|[O0]-[O0]))"
)
_WHITE_MARK_RE = re.compile(r"[\u25cb\u25a1\u25fb\u26aa\u2b1c]|\bWhite\s+to\s+(?:move|play)\b", re.IGNORECASE)
_BLACK_MARK_RE = re.compile(r"[\u25cf\u25a0\u25fc\u26ab\u2b1b]|\bBlack\s+to\s+(?:move|play)\b", re.IGNORECASE)


def _stated_side(text: str) -> Optional[str]:
    white = bool(_WHITE_MARK_RE.search(text))
    black = bool(_BLACK_MARK_RE.search(text))
    if white == black:
        return None
    return "w" if white else "b"


def _is_label(text: str) -> bool:
    text = text.strip()
    words = text.split()
    if not text or len(text) > 40 or len(words) > 4 or text[-1] in ".!?,;:)":
        return False
    return all(w[0].isupper() or w[0].isdigit() or not w[0].isalnum() for w in words)


def _reads_as_sentence(text: str) -> bool:
    return len(text.split()) >= 6 and bool(_FULL_STOP_RE.search(text))


def _clean_note(text: str) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    text = text.lstrip(",;: ").strip()
    if text.startswith(".") and not text.startswith(".."):
        text = text[1:].lstrip(",;: ")
    while text and text[0] in ")]":
        text = text[1:].lstrip(",;: ")
    while text and text[-1] in "([":
        text = text[:-1].rstrip()
    if text.startswith("(") and text.count("(") > text.count(")"):
        text = text[1:].lstrip()
    if text.endswith(")") and text.count(")") > text.count("("):
        text = text[:-1].rstrip()
    return text if any(ch.isalnum() for ch in text) else ""


def _context(text: str, start: int, end: int, limit: int = 220) -> str:
    left = max(0, start - limit // 2)
    right = min(len(text), end + limit // 2)
    return re.sub(r"\s+", " ", text[left:right]).strip()


def _diagram_info(el: DiagramElement, confirmed: bool, role: str) -> dict:
    return {
        "page": el.page,
        "index": el.index,
        "source": el.source,
        "confidence": round(float(el.confidence), 4),
        "confirmed": confirmed,
        "role": role,
    }


class GameTreeBuilder:
    def __init__(
        self,
        body_size: float = 10.0,
        bold_mode: bool = True,
        repair_hook: Optional[RepairHook] = None,
    ):
        self.body_size = body_size or 10.0
        self.bold_mode = bold_mode
        self.repair_hook = repair_hook

        self.games: List[Game] = []
        self.game: Optional[Game] = None
        self.diagrams: List[DiagramRecord] = []
        self.orphans: List[dict] = []
        self.failed_pages: List[int] = []

        self._buffer: List[Tuple[Paragraph, bool]] = []
        self._pendings: List[_Pending] = []
        self._seq = 0
        self._para_text = ""
        self._ended_on_move = False
        self._prev_was_diagram = False
        self._previous_text_page = 0
        self._run_provider: Optional[Callable[[], List[MoveToken]]] = None

    def feed(self, element: Element) -> None:
        self._seq += 1
        if isinstance(element, DiagramElement):
            self._on_diagram(element)
            self._prev_was_diagram = True
        else:
            carry = self._ended_on_move and (self._prev_was_diagram or element.page == self._previous_text_page + 1)
            self._ended_on_move = False
            self._prev_was_diagram = False
            self._read_paragraph(element, carry)
            self._previous_text_page = element.page
        if self.game is not None:
            self.game.end_page = max(self.game.end_page, element.page)

    def finish(self) -> BuildResult:
        for pending in list(self._pendings):
            self._flush_pending(pending)
        for game in self.games:
            start = self._trailing_start(game)
            if start is not None:
                del game.blocks[start:]
            _assign_main_comments(game)
        self.games.sort(key=lambda g: g.order)
        for i, game in enumerate(self.games):
            game.index = i
        return BuildResult(
            games=self.games,
            diagrams=self.diagrams,
            orphan_moves=self.orphans,
            bold_mode=self.bold_mode,
            failed_pages=self.failed_pages,
        )

    def _read_paragraph(self, para: Paragraph, carry: bool) -> None:
        game = self.game
        games = len(self.games)
        orphans = len(self.orphans)
        before = (game.cur, game.tokens_total, len(game.unresolved), len(game.blocks)) if game is not None else None
        try:
            self._on_paragraph(para, carry)
        except Exception as exc:
            print(f"Paragraph on page {para.page} could not be analysed: {exc!r}")
            self.failed_pages.append(para.page)
            if before is not None and len(self.games) == games:
                self.game = game
                game.cur, game.tokens_total = before[0], before[1]
                del game.unresolved[before[2]:]
                del game.blocks[before[3]:]
            del self.orphans[orphans:]
            self._keep_unread(para)

    def _keep_unread(self, para: Paragraph) -> None:
        game = self.game
        text = para.text
        segments: List[Segment] = []
        cursor = 0
        for tok in tokenize(text, para.bold):
            if not isinstance(tok, MoveToken) or not tok.numbered:
                continue
            if tok.start > cursor:
                segments.append(Segment("text", text[cursor : tok.start]))
            cursor = tok.end
            segments.append(Segment("unplaced", tok.text, reason=UNREAD_REASON, source_text=text[tok.start:tok.end]))
            record = {"text": tok.text, "page": para.page, "reason": UNREAD_REASON,
                      "context": _context(text, tok.start, tok.end)}
            (game.unresolved if game is not None else self.orphans).append(record)
            if game is not None:
                game.tokens_total += 1
        if cursor < len(text):
            segments.append(Segment("text", text[cursor:]))
        if game is None:
            self._buffer.append((para, False))
            return
        game.blocks.append(Block(kind="text", page=para.page, paragraph=para, segments=segments))

    def _add_child(
        self,
        game: Game,
        parent: Node,
        move: chess.Move,
        tok: Optional[MoveToken],
        main: bool,
        page: int,
        repair_source: Optional[str] = None,
    ) -> Node:
        for child in parent.children:
            if child.move == move:
                if main and not child.is_main:
                    child.is_main = True
                    child.anchor = child
                    parent.children.remove(child)
                    parent.children.insert(0, child)
                return child

        is_null = not bool(move)
        board = parent.board.copy(stack=False)
        san = "--" if is_null else board.san(move)
        board.push(move)
        node = Node(
            id=len(game.nodes),
            parent=parent,
            board=board,
            ply=parent.ply + 1,
            move=move,
            san=san,
            is_main=main,
            is_null=is_null,
            original=tok.text if tok is not None else "",
            suffix=tok.suffix if tok is not None else "",
            repaired=repair_source is not None,
            repair_source=repair_source,
            page=page,
        )
        node.anchor = node if main else game.main_tip
        game.nodes.append(node)

        if main:
            parent.children.insert(0, node)
        elif is_null:
            parent.children.append(node)
        else:
            idx = len(parent.children)
            while idx > 0 and parent.children[idx - 1].is_null:
                idx -= 1
            parent.children.insert(idx, node)
        return node

    def _advance(self, game: Game, parent: Node, move: chess.Move, tok: MoveToken, main: bool, page: int,
                 repair_source: Optional[str] = None) -> Node:
        node = self._add_child(game, parent, move, tok, main=main, page=page, repair_source=repair_source)
        game.cur = node
        if node.is_main and node.ply > game.main_tip.ply:
            game.main_tip = node
        return node

    def _derive_header(self, paras: Sequence[Tuple[Paragraph, bool]], page: int):
        heading_idx = None
        for i in range(len(paras) - 1, -1, -1):
            if paras[i][1] and page - paras[i][0].page <= 1:
                if heading_idx is None:
                    heading_idx = i
                if not _reads_as_sentence(paras[i][0].text):
                    heading_idx = i
                    break
        if heading_idx is None:
            intro = [p for p, is_h in paras if p.page == page and not is_h][-3:]
            return "", "", intro

        heading_page = paras[heading_idx][0].page
        title = paras[heading_idx][0].text.strip()
        subtitle: List[str] = []
        j = heading_idx - 1
        while j >= 0 and len(subtitle) < 3:
            p, is_h = paras[j]
            if is_h or p.page != heading_page or len(p.text) > 40 or p.n_lines > 1:
                break
            subtitle.insert(0, p.text.strip())
            j -= 1
        k = heading_idx + 1
        while k < len(paras):
            p, is_h = paras[k]
            if is_h or not p.centered or len(p.text) > 100:
                break
            subtitle.append(p.text.strip())
            k += 1
        intro = [p for p, is_h in paras[k:] if not is_h or _reads_as_sentence(p.text)]
        return title, " \u00b7 ".join(subtitle), intro

    @staticmethod
    def _trailing_start(game: Game, upto: Optional[int] = None) -> Optional[int]:
        blocks = game.blocks
        upto = len(blocks) if upto is None else max(0, min(upto, len(blocks)))
        last_move = max((i for i in range(upto) if blocks[i].has_moves), default=-1)
        heading = next((i for i in range(last_move + 1, upto) if blocks[i].kind == "heading"), None)
        if heading is None:
            return None
        start = heading
        while (
            start - 1 > last_move
            and heading - (start - 1) <= 3
            and blocks[start - 1].kind == "text"
            and blocks[start - 1].paragraph is not None
            and _is_label(blocks[start - 1].paragraph.text)
        ):
            start -= 1
        return start

    def _steal_trailing_prose(self, game: Game, upto: Optional[int] = None) -> List[Tuple[Paragraph, bool]]:
        blocks = game.blocks
        start = self._trailing_start(game, upto)
        if start is None:
            if upto is None:
                return []
            start = max(0, min(upto, len(blocks)))
        stolen = [(b.paragraph, b.kind == "heading") for b in blocks[start:] if b.paragraph is not None]
        del blocks[start:]
        return stolen

    def _begin_game(
        self,
        board: chess.Board,
        page: int,
        kind: str,
        order: int,
        prose: Sequence[Tuple[Paragraph, bool]] = (),
        start_record: Optional[DiagramRecord] = None,
        loose_main: bool = False,
    ) -> Game:
        prev = self.game
        title, subtitle, intro = self._derive_header(list(prose), page)

        root = Node(id=0, parent=None, board=board, ply=_root_ply(board), page=page)
        root.anchor = root
        game = Game(
            index=len(self.games), root=root, kind=kind, start_page=page, end_page=page,
            order=order, loose_main=loose_main,
        )
        game.titled = bool(title)

        resumes = (
            not title
            and start_record is not None
            and prev is not None
            and not prev.closed
            and prev.titled
            and board.fullmove_number > prev.main_tip.move_number
        )
        if resumes:
            title, subtitle, game.titled = prev.title, prev.subtitle, True
            game.continuity = "gap"
            game.gap_reason = (
                f"The book jumps from move {prev.main_tip.move_number} to the diagram on page "
                f"{start_record.element.page} (move {board.fullmove_number}); "
                "the moves in between are not printed."
            )
        if not title:
            if start_record is not None:
                el = start_record.element
                captions = [p.text.strip() for p in intro] + [self._para_text]
                numbered = _CAPTION_NUMBER_RE.match(captions[0])
                title = (
                    f"Position {numbered.group(1)}" if numbered
                    else f"Position \u2013 page {el.page}, diagram {el.index}"
                )
            else:
                title = f"Game \u2013 page {page}"
        game.title, game.subtitle = title, subtitle

        for para in intro:
            game.blocks.append(
                Block(kind="text", page=para.page, paragraph=para, segments=[Segment("text", para.text)])
            )
        if start_record is not None:
            start_record.game, start_record.node, start_record.role = game, root, "start"
            root.diagrams.append(_diagram_info(start_record.element, confirmed=True, role="start"))
            game.blocks.append(Block(kind="diagram", page=start_record.element.page, diagram=start_record))

        self.games.append(game)
        self.game = game
        self._buffer = []
        return game

    @staticmethod
    def _match_diagram(game: Game, placement: str) -> Optional[Node]:
        seen = set()
        for node in [game.cur, game.main_tip] + game.nodes[::-1]:
            if node.id in seen:
                continue
            seen.add(node.id)
            if node.board.board_fen() == placement:
                return node
        return None

    def _on_diagram(self, el: DiagramElement) -> None:
        record = DiagramRecord(element=el)
        self.diagrams.append(record)
        game = self.game

        node = self._match_diagram(game, el.placement) if game is not None else None
        if node is not None:
            record.game, record.node, record.role = game, node, "checkpoint"
            node.diagrams.append(_diagram_info(el, confirmed=True, role="checkpoint"))
            game.blocks.append(Block(kind="diagram", page=el.page, diagram=record))
            return

        for pending in [p for p in self._pendings if p.stale]:
            self._flush_pending(pending)
        while len(self._pendings) >= MAX_PENDING_DIAGRAMS:
            self._flush_pending(self._pendings[0])

        pending = _Pending(record=record, order=self._seq)
        if game is not None and game.closed:
            self.game = None
        elif game is not None:
            pending.host_game = game
            game.blocks.append(Block(kind="diagram", page=el.page, diagram=record))
        if pending.host_game is None:
            claimed = {
                id(p)
                for other in self._pendings
                for p in [q for q, is_h in other.pre if not is_h] + other.captions
            }
            pending.pre = [(p, is_h) for p, is_h in self._buffer if is_h or id(p) not in claimed]
        self._pendings.append(pending)

    def _link_checkpoint(self, pending: _Pending, node: Node) -> None:
        game = self.game
        self._pendings.remove(pending)
        record = pending.record
        record.game, record.node, record.role = game, node, "checkpoint"
        node.diagrams.append(_diagram_info(record.element, True, "checkpoint"))
        host = pending.host_game
        if host is not game:
            if host is not None:
                host.blocks = [b for b in host.blocks if b.diagram is not record]
            game.blocks.append(Block(kind="diagram", page=record.element.page, diagram=record))

    def _flush_pending(self, pending: _Pending) -> None:
        if pending in self._pendings:
            self._pendings.remove(pending)
        el = pending.record.element
        host = pending.host_game
        prose: List[Tuple[Paragraph, bool]] = []
        captions: List[Paragraph] = []

        if host is not None:
            idx = next((i for i, b in enumerate(host.blocks) if b.diagram is pending.record), None)
            if idx is None or not _is_foreign(el.placement, [n.board.board_fen() for n in host.nodes]):
                pending.record.game = host
                return
            first = idx
            while first > 0 and idx - first < 2:
                above = host.blocks[first - 1]
                if not (
                    above.kind == "heading"
                    or (
                        above.kind == "text" and not above.has_moves and above.page == el.page
                        and above.paragraph is not None and _is_label(above.paragraph.text)
                    )
                ):
                    break
                first -= 1
            last = idx + 1
            label = host.blocks[last] if last < len(host.blocks) else None
            if (
                label is not None and label.kind == "heading" and label.page == el.page
                and label.paragraph is not None and len(label.paragraph.text) <= 30
                and _CAPTION_NUMBER_RE.match(label.paragraph.text.strip())
            ):
                last += 1
            while (
                last < len(host.blocks) and last - idx <= 8
                and host.blocks[last].kind == "text" and not host.blocks[last].has_moves
                and host.blocks[last].page == el.page
            ):
                last += 1
            prose = [(b.paragraph, True) for b in host.blocks[first:idx] if b.paragraph is not None]
            captions = [b.paragraph for b in host.blocks[idx + 1 : last] if b.paragraph is not None]
            del host.blocks[first:last]
        else:
            prose = pending.pre
            captions = pending.captions[:8]
            used = {id(p) for p, _ in prose} | {id(p) for p in captions}
            self._buffer = [(p, h) for p, h in self._buffer if id(p) not in used]

        title, subtitle, intro = self._derive_header(prose, el.page)
        numbered = _CAPTION_NUMBER_RE.match(captions[0].text.strip()) if captions else None
        if numbered:
            subtitle = " \u00b7 ".join(t for t in (title, subtitle) if t)
            title = numbered.group(1)
        side = el.turn or _stated_side(" ".join(c.text for c in captions[:2]))

        turn = chess.BLACK if side == "b" else chess.WHITE
        board = board_from_placement(el.placement, turn)
        if board is None and side is None:
            board = board_from_placement(el.placement, chess.BLACK)
        if board is None:
            return

        root = Node(id=0, parent=None, board=board, ply=_root_ply(board), page=el.page)
        root.anchor = root
        game = Game(
            index=len(self.games), root=root, kind="position",
            start_page=el.page, end_page=el.page, order=pending.order,
        )
        if title and re.fullmatch(r"\W*\d{1,5}\W*", title):
            title = f"Position {title.strip()}"
        game.title = title or f"Position \u2013 page {el.page}, diagram {el.index}"
        game.subtitle = subtitle
        game.titled = bool(title)
        game.turn_known = side is not None
        game.closed = True
        pending.record.game, pending.record.node, pending.record.role = game, root, "unlinked"
        root.diagrams.append(_diagram_info(el, confirmed=False, role="unlinked"))
        for para in intro:
            game.blocks.append(
                Block(kind="text", page=para.page, paragraph=para, segments=[Segment("text", para.text)])
            )
        game.blocks.append(Block(kind="diagram", page=el.page, diagram=pending.record))
        for para in captions:
            game.blocks.append(
                Block(kind="text", page=para.page, paragraph=para, segments=[Segment("text", para.text)])
            )
        self.games.append(game)

    @staticmethod
    def _score_start(board: Optional[chess.Board], chain: Sequence[MoveToken]) -> int:
        if board is None:
            return 0
        board = board.copy(stack=False)
        played = 0
        for tok in chain:
            move = parse_token_move(board, tok)
            if move is None and played == 0:
                move = _en_passant_first_move(board, tok)
                if move is not None:
                    board.ep_square = move.to_square
            if move is None:
                break
            board.push(move)
            played += 1
        return played

    @staticmethod
    def _pending_board(pending: _Pending, tok: MoveToken) -> Optional[chess.Board]:
        if pending.stale or tok.color is None:
            return None
        turn = chess.WHITE if tok.color == "w" else chess.BLACK
        return board_from_placement(pending.record.element.placement, turn, tok.number or 1)

    def _pending_is_foreign(self, pending: _Pending) -> bool:
        game = self.game
        if game is None:
            return True
        return _is_foreign(
            pending.record.element.placement,
            [game.cur.board.board_fen(), game.main_tip.board.board_fen()],
        )

    def _best_pending(self, tok: MoveToken, chain: Sequence[MoveToken], foreign_only: bool = False):
        best, best_score = None, 0
        for pending in reversed(self._pendings):
            if foreign_only and not self._pending_is_foreign(pending):
                continue
            score = self._score_start(self._pending_board(pending, tok), chain)
            if score > best_score:
                best, best_score = pending, score
        return best, best_score

    def _start_from_pending(self, pending: _Pending, tok: MoveToken, page: int, loose_main: bool) -> Optional[Game]:
        board = self._pending_board(pending, tok)
        if board is None:
            return None
        if parse_token_move(board, tok) is None:
            ep = _en_passant_first_move(board, tok)
            if ep is None:
                return None
            board.ep_square = ep.to_square

        for older in self._pendings[: self._pendings.index(pending)]:
            self._flush_pending(older)
        self._pendings.remove(pending)

        host = pending.host_game
        if host is not None:
            idx = next((i for i, b in enumerate(host.blocks) if b.diagram is pending.record), len(host.blocks))
            prose = self._steal_trailing_prose(host, idx)
            for other in self._pendings:
                if other.host_game is host:
                    other.host_game = None
        else:
            prose = list(self._buffer)
        return self._begin_game(
            board, page, "fragment", order=pending.order, prose=prose,
            start_record=pending.record, loose_main=loose_main,
        )

    def _start_from_initial(self, tok: MoveToken, page: int, loose_main: bool) -> Optional[Game]:
        board = chess.Board()
        if parse_token_move(board, tok) is None:
            return None
        prev = self.game
        if prev is not None and not prev.closed:
            prose = self._steal_trailing_prose(prev)
        else:
            prose = list(self._buffer)
        return self._begin_game(board, page, "game", order=self._seq, prose=prose, loose_main=loose_main)

    def _try_new_start(
        self,
        tok: MoveToken,
        chain: Sequence[MoveToken],
        page: int,
        loose_main: bool,
        initial_min: int = 1,
    ) -> Optional[Node]:
        if not tok.numbered:
            return None
        pending, pending_score = self._best_pending(tok, chain)
        initial_score = 0
        if tok.number == 1 and tok.color == "w":
            initial_score = self._score_start(chess.Board(), chain)

        game = None
        if pending is not None and pending_score >= initial_score:
            game = self._start_from_pending(pending, tok, page, loose_main)
        elif initial_score >= initial_min:
            game = self._start_from_initial(tok, page, loose_main)
        if game is None:
            return None
        move = parse_token_move(game.root.board, tok)
        if move is None:
            return None
        return self._advance(game, game.root, move, tok, main=True, page=page)

    def _repair(self, parent: Node, tok: MoveToken, context: str, chain: Sequence[MoveToken] = ()):
        board = parent.board
        if tok.dotless:
            return None, None
        if tok.color is not None and board.turn != (chess.WHITE if tok.color == "w" else chess.BLACK):
            return None, None
        if parse_lan(tok.san) is None:
            move, _ = repair_move(board, tok.san)
            if move is not None:
                return move, "ocr"
            run = self._run_provider() if self._run_provider is not None else list(chain)
            rest = list(run[1:]) if run and run[0] is tok else []
            candidates = repair_candidates(board, tok.san) if rest else []
            if len(candidates) > 1:
                scored = []
                for cand, _san in candidates:
                    after = board.copy(stack=False)
                    after.push(cand)
                    scored.append((self._score_start(after, rest), cand))
                scored.sort(key=lambda item: -item[0])
                if scored[0][0] > scored[1][0]:
                    return scored[0][1], "lookahead"
        if self.repair_hook is not None:
            legal = [board.san(m) for m in board.legal_moves]
            try:
                suggestion = self.repair_hook(board.fen(), tok.text, context, legal)
            except Exception as exc:
                print(f"Move repair hook failed for {tok.text!r}: {exc}")
                suggestion = None
            if suggestion and suggestion in legal:
                return board.parse_san(suggestion), "llm"
        return None, None

    def _place_main(self, tok: MoveToken, adjacent: bool, chain: Sequence[MoveToken], page: int, context: str):
        game = self.game
        ply = _token_ply(tok)

        if game is not None and not game.closed:
            tip = game.main_tip
            fits = (ply == tip.ply + 1) if ply is not None else (adjacent and game.cur is tip)
            if fits:
                move = parse_token_move(tip.board, tok)
                if move is not None:
                    return self._advance(game, tip, move, tok, main=True, page=page)
                move, source = self._repair(tip, tok, context, chain)
                if move is not None:
                    return self._advance(game, tip, move, tok, main=True, page=page, repair_source=source)

        return self._try_new_start(
            tok, chain, page, loose_main=False, initial_min=2 if tok.dotless else 1
        )

    def _place_side(self, tok: MoveToken, adjacent: bool, chain: Sequence[MoveToken], page: int, context: str):
        game = self.game
        ply = _token_ply(tok)

        if game is None:
            node = self._try_new_start(tok, chain, page, loose_main=True, initial_min=2)
            return node, None if node is not None else "no position to play this move from"

        cur = game.cur
        continues = (ply == cur.ply + 1) if ply is not None else adjacent
        as_main = game.loose_main and cur is game.main_tip and not game.closed

        if continues:
            move = parse_token_move(cur.board, tok)
            if move is not None:
                return self._advance(game, cur, move, tok, main=as_main, page=page), None
        if ply is None:
            if continues:
                move, source = self._repair(cur, tok, context, chain)
                if move is not None:
                    return self._advance(game, cur, move, tok, main=as_main, page=page, repair_source=source), None
            return None, "illegal in the position reached by the preceding move"

        pending, _ = self._best_pending(tok, chain, foreign_only=True)
        if pending is not None:
            new_game = self._start_from_pending(pending, tok, page, loose_main=True)
            if new_game is not None:
                move = parse_token_move(new_game.root.board, tok)
                if move is not None:
                    return self._advance(new_game, new_game.root, move, tok, main=True, page=page), None

        for anc in cur.ancestors():
            if anc.ply < ply - 1:
                break
            if anc.ply == ply - 1:
                move = parse_token_move(anc.board, tok)
                if move is not None:
                    return self._advance(game, anc, move, tok, main=False, page=page), None

        if ply == cur.ply + 2 and not cur.is_null and not cur.board.is_check():
            passed = cur.board.copy(stack=False)
            passed.push(chess.Move.null())
            move = parse_token_move(passed, tok)
            if move is not None:
                null_node = self._add_child(game, cur, chess.Move.null(), None, main=False, page=page)
                return self._advance(game, null_node, move, tok, main=False, page=page), None

        main_nodes = [game.root] + game.main_line
        candidates = [n for n in main_nodes[::-1] if n.ply == ply - 1]
        candidates += [n for n in game.nodes[::-1] if n.ply == ply - 1 and not n.is_main and n.parent is not None]
        for cand in candidates:
            move = parse_token_move(cand.board, tok)
            if move is not None:
                return self._advance(game, cand, move, tok, main=False, page=page), None

        node = self._try_new_start(tok, chain, page, loose_main=True, initial_min=2)
        if node is not None:
            return node, None

        if continues:
            move, source = self._repair(cur, tok, context, chain)
            if move is not None:
                return self._advance(game, cur, move, tok, main=as_main, page=page, repair_source=source), None

        return None, "no position in this game where the move is legal at this move number"

    def _is_heading(self, para: Paragraph, tokens: Sequence[object]) -> bool:
        if any(isinstance(t, MoveToken) and t.numbered for t in tokens):
            return False
        if any(isinstance(t, MarkToken) and t.kind == "result" for t in tokens):
            return False
        text = para.text.strip()
        if not text or len(text) > 140:
            return False
        if para.heading_hint:
            return True
        if para.size >= self.body_size * 1.18:
            return True
        return para.all_bold and para.n_lines <= 2 and not text[0].islower()

    def _on_paragraph(self, para: Paragraph, carry: bool) -> None:
        text = para.text
        self._para_text = text
        tokens = tokenize(text, para.bold)
        _number_leading_reply(text, tokens, self.game.cur if self.game is not None else None)
        heading = self._is_heading(para, tokens)
        move_tokens = [t for t in tokens if isinstance(t, MoveToken)]

        segments: List[Segment] = []
        fresh: List[Node] = []
        paren_stack: list = []
        cursor = 0
        lead_end = 0
        placed_any = False
        offset = 0

        flow = _Flow()
        if carry and self.game is not None:
            cur = self.game.cur
            flow = _Flow(adj_end=0, prev_color=cur.color, prev_placed=True,
                         prev_main=cur.is_main and cur is self.game.main_tip)

        def chain_from(tok: MoveToken, limit: int = 8) -> List[MoveToken]:
            idx = move_tokens.index(tok)
            chain = [tok]
            for nxt in move_tokens[idx + 1 : idx + limit]:
                if text[chain[-1].end : nxt.start].strip():
                    break
                chain.append(nxt)
            return chain

        for tok in tokens:
            if isinstance(tok, MarkToken):
                if tok.kind == "open":
                    adj_ok = flow.adj_end is not None and not text[flow.adj_end : tok.start].strip()
                    paren_stack.append((self.game, self.game.cur if self.game else None, adj_ok,
                                        flow.prev_color, flow.prev_placed, flow.prev_main))
                    flow.adj_end = None
                elif tok.kind == "close":
                    flow.adj_end = None
                    if paren_stack:
                        game_then, node_then, adj_ok, color, placed, was_main = paren_stack.pop()
                        if game_then is self.game and node_then is not None:
                            self.game.cur = node_then
                        if adj_ok:
                            flow = _Flow(adj_end=tok.end, prev_color=color, prev_placed=placed, prev_main=was_main)
                elif tok.kind == "result":
                    game = self.game
                    standalone = len(text.strip()) <= 12
                    after_main = (
                        flow.prev_main and flow.adj_end is not None
                        and not text[flow.adj_end : tok.start].strip() and not text[tok.end :].strip()
                    )
                    if game is not None and not game.closed and (tok.bold or standalone or after_main):
                        game.result = tok.value
                        game.closed = True
                continue

            adjacent = flow.adj_end is not None and not text[flow.adj_end : tok.start].strip()
            leading = not text[lead_end : tok.start].strip()

            if not tok.numbered:
                is_reply = adjacent and flow.prev_color == "w" and tok.color in (None, "b")
                if not is_reply:
                    continue

            if tok.start > cursor:
                segments.append(Segment("text", text[cursor : tok.start]))
            cursor = tok.end
            context = _context(text, tok.start, tok.end)

            node: Optional[Node] = None
            reason: Optional[str] = None
            main_cand = False
            if adjacent and flow.prev_placed is False:
                reason = "follows a move that could not be placed"
            else:
                if tok.numbered:
                    main_cand = tok.bold or (leading and not self.bold_mode)
                else:
                    main_cand = flow.prev_main
                if main_cand and self._continues_side_line(tok, adjacent, flow):
                    main_cand = False
                chain = chain_from(tok)
                self._run_provider = lambda tok=tok: chain_from(tok, MAX_REPAIR_LOOKAHEAD)
                game_before = self.game
                if main_cand:
                    node = self._place_main(tok, adjacent, chain, para.page, context)
                if node is None:
                    node, reason = self._place_side(tok, adjacent, chain, para.page, context)
                if placed_any and game_before is not None and self.game is not game_before:
                    game_before.blocks.append(
                        Block(kind="text", page=para.page, paragraph=para, segments=segments,
                              has_moves=True, offset=offset)
                    )
                    if fresh:
                        _assign_side_notes(segments, fresh)
                    segments, fresh = [], []
                    offset = tok.start

            if self.game is not None:
                self.game.tokens_total += 1
            if node is not None:
                segments.append(Segment("move", tok.text, node=node, source_text=text[tok.start:tok.end]))
                if not node.is_main and not node.lead_in and not node.comment and node not in fresh:
                    fresh.append(node)
                placed_any = True
                placement = node.board.board_fen()
                for pending in list(self._pendings):
                    if pending.record.element.placement == placement:
                        self._link_checkpoint(pending, node)
                    else:
                        pending.stale = True
                flow.prev_color = node.color
            else:
                segments.append(Segment("unplaced", tok.text, reason=reason, source_text=text[tok.start:tok.end]))
                record = {"text": tok.text, "page": para.page, "reason": reason, "context": context}
                (self.game.unresolved if self.game is not None else self.orphans).append(record)
                flow.prev_color = tok.color or ("b" if flow.prev_color == "w" else None)
            flow.prev_placed = node is not None
            flow.prev_main = node is not None and node.is_main
            flow.prev_bold = tok.bold
            flow.adj_end = tok.end
            if leading:
                lead_end = tok.end

        if cursor < len(text):
            segments.append(Segment("text", text[cursor:]))
        self._ended_on_move = bool(
            flow.adj_end is not None and flow.prev_placed and not text[flow.adj_end :].strip()
        )

        self._file_paragraph(para, segments, heading, placed_any, offset)
        if fresh:
            _assign_side_notes(segments, fresh)

    def _continues_side_line(self, tok: MoveToken, adjacent: bool, flow: _Flow) -> bool:
        if not adjacent or not flow.prev_placed or flow.prev_main or flow.prev_bold != tok.bold:
            return False
        cur = self.game.cur if self.game is not None else None
        return cur is not None and _token_ply(tok) == cur.ply + 1 and parse_token_move(cur.board, tok) is not None

    def _file_paragraph(
        self, para: Paragraph, segments: List[Segment], heading: bool, placed_any: bool, offset: int = 0
    ) -> None:
        game = self.game
        if game is not None and game.closed and heading:
            self.game = game = None

        if game is None or (game.closed and not placed_any):
            if heading and para.size >= self.body_size * 1.5:
                self._buffer = []
            self._buffer.append((para, heading))
            pending = self._pendings[-1] if self._pendings else None
            if pending is not None and pending.host_game is None and not pending.captions_closed:
                if heading and (pending.captions or len(para.text) > 30):
                    pending.captions_closed = True
                else:
                    pending.captions.append(para)
            return

        game.blocks.append(
            Block(kind="heading" if heading else "text", page=para.page, paragraph=para,
                  segments=segments, has_moves=placed_any, offset=offset)
        )


def _split_between(text: str) -> Tuple[str, str]:
    body = text.rstrip()
    cut = None
    for m in _SENTENCE_END_RE.finditer(body):
        if not _ABBREVIATION_RE.search(body[: m.start() + 1]):
            cut = m
    if cut is None:
        return "", text
    return text[: cut.end()], text[cut.end() :]


def _assign_side_notes(segments: List[Segment], fresh: List[Node]) -> None:
    move_idx = [i for i, s in enumerate(segments) if s.kind in ("move", "unplaced")]
    fresh_ids = {id(n) for n in fresh}

    for i in move_idx:
        node = segments[i].node
        if node is None or id(node) not in fresh_ids:
            continue
        fresh_ids.discard(id(node))
        node.side_note_source = (segments, i)
        node.lead_in, node.comment = _side_notes(segments, i)


def _side_notes(segments: List[Segment], move_index: int) -> Tuple[str, str]:
    before = move_index
    while before > 0 and segments[before - 1].kind == "text":
        before -= 1
    after = move_index + 1
    while after < len(segments) and segments[after].kind == "text":
        after += 1
    preceding = "".join(seg.text for seg in segments[before:move_index])
    following = "".join(seg.text for seg in segments[move_index + 1:after])
    return (
        _clean_note(_split_between(preceding)[1]),
        _clean_note(following if after == len(segments) else _split_between(following)[0]),
    )


def _assign_main_comments(game: Game) -> None:
    anchor: Optional[Node] = None
    detached = False
    parts: Dict[int, List[str]] = {}
    by_id = {n.id: n for n in game.nodes}
    intro: List[str] = []

    def push(line: List[str]) -> None:
        if not line or detached:
            return
        target = intro if anchor is None else parts.setdefault(anchor.id, [])
        target.append("".join(line))

    for block in game.blocks:
        if block.kind == "diagram":
            continue
        if block.kind == "heading":
            detached = anchor is not None
            continue
        line: List[str] = []
        for seg in block.segments:
            if seg.kind == "move" and seg.node is not None and seg.node.is_main and seg.node.id in by_id:
                push(line)
                line = []
                anchor = seg.node
                detached = False
                continue
            line.append(seg.text)
        push(line)

    for node_id, chunks in parts.items():
        by_id[node_id].comment = "\n".join(c for c in (_clean_note(x) for x in chunks) if c)
    game.root.comment = "\n".join(c for c in (_clean_note(x) for x in intro) if c)


def detect_bold_mode(elements: Sequence[Element]) -> bool:
    bold = plain = 0
    for el in elements:
        if not isinstance(el, Paragraph):
            continue
        for tok in tokenize(el.text, el.bold):
            if isinstance(tok, MoveToken) and tok.numbered:
                if tok.bold:
                    bold += 1
                else:
                    plain += 1
    return bold >= 5 and plain >= 1


def build_games(
    elements: Sequence[Element],
    body_size: float = 10.0,
    repair_hook: Optional[RepairHook] = None,
    bold_mode: Optional[bool] = None,
) -> BuildResult:
    if bold_mode is None:
        bold_mode = detect_bold_mode(elements)
    builder = GameTreeBuilder(body_size=body_size, bold_mode=bold_mode, repair_hook=repair_hook)
    for element in elements:
        builder.feed(element)
    return builder.finish()
