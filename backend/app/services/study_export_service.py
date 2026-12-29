from __future__ import annotations

from typing import Dict, List, Optional

import chess

from app.services.book_layout_service import DiagramElement, Element
from app.services.game_tree_service import Block, BuildResult, DiagramRecord, Game, Node


def _diagram_fen(record: DiagramRecord) -> str:
    if record.node is not None:
        return record.node.board.fen()
    el = record.element
    return f"{el.placement} {el.turn or 'w'} - - 0 1"


def _node_dict(node: Node) -> dict:
    move = node.move if node.move else None
    return {
        "id": node.id,
        "parent": node.parent.id if node.parent is not None else None,
        "ply": node.ply,
        "move_number": node.move_number if node.parent is not None else None,
        "color": node.color if node.parent is not None else None,
        "san": node.san or None,
        "label": node.label,
        "uci": move.uci() if move else None,
        "from_square": chess.square_name(move.from_square) if move else None,
        "to_square": chess.square_name(move.to_square) if move else None,
        "fen": node.board.fen(),
        "is_main": node.is_main or node.parent is None,
        "is_null": node.is_null,
        "nag": node.suffix or "",
        "original": node.original or "",
        "repaired": node.repaired,
        "repair_source": node.repair_source,
        "page": node.page,
        "children": [c.id for c in node.children],
        "anchor": node.anchor.id if node.anchor is not None else None,
        "lead_in": node.lead_in or "",
        "comment": node.comment or "",
        "diagrams": list(node.diagrams),
    }


def _block_segments(block: Block, replacements: Optional[Dict[int, str]] = None, *, source_text=False) -> List[dict]:
    if block.kind == "diagram" and block.diagram is not None:
        record = block.diagram
        el = record.element
        fen = _diagram_fen(record)
        linked_turn = record.node is not None and (
            record.node.parent is not None or (record.game is not None and record.game.turn_known)
        )
        return [{
            "type": "diagram",
            "node": record.node.id if record.node is not None else None,
            "fen": fen,
            "active_color": fen.split()[1] if linked_turn else el.turn,
            "page": el.page,
            "index": el.index,
            "role": record.role,
            "confirmed": record.role in ("checkpoint", "start"),
            "source": el.source,
            "confidence": round(float(el.confidence), 4),
        }]

    out: List[dict] = []
    if block.kind == "heading":
        text = "".join(seg.text for seg in block.segments).strip()
        return [{"type": "heading", "text": text, "page": block.page}] if text else []
    for seg in block.segments:
        printed = seg.source_text if source_text and seg.source_text is not None else seg.text
        if seg.kind == "move" and seg.node is not None:
            out.append({"type": "move", "text": printed, "node": seg.node.id})
        elif seg.kind == "unplaced":
            out.append({"type": "unplaced", "text": printed, "reason": seg.reason})
        elif seg.text:
            text = replacements.get(id(seg), seg.text) if replacements is not None else seg.text
            out.append({"type": "text", "text": text})
    if out:
        out.append({"type": "break", "page": block.page})
    return out


def _line_from(node: Node) -> List[Node]:
    line = [node]
    while line[-1].children:
        line.append(line[-1].children[0])
    return line


def _game_dict(game: Game) -> dict:
    main_line = game.main_line
    content: List[dict] = []
    for block in game.blocks:
        content.extend(_block_segments(block))

    moves = [n for n in game.nodes if n.parent is not None and not n.is_null]
    diagrams = [d for n in game.nodes for d in n.diagrams]
    unplaced = len(game.unresolved)
    return {
        "id": game.index,
        "kind": game.kind,
        "title": game.title,
        "subtitle": game.subtitle,
        "start_page": game.start_page,
        "end_page": game.end_page,
        "start_fen": game.root.board.fen(),
        "start_source": "initial" if game.kind == "game" else "diagram",
        "side_to_move_known": game.turn_known,
        "result": game.result,
        "continuity": game.continuity,
        "gap_reason": game.gap_reason,
        "root": game.root.id,
        "main_line": [n.id for n in main_line],
        "nodes": [_node_dict(n) for n in game.nodes],
        "content": content,
        "unresolved": list(game.unresolved),
        "stats": {
            "moves_in_text": game.tokens_total,
            "moves_placed": game.tokens_total - unplaced,
            "unplaced": unplaced,
            "main_moves": len(main_line),
            "variation_moves": len(moves) - len(main_line),
            "repaired": sum(1 for n in moves if n.repaired),
            "diagrams": len(diagrams),
            "diagrams_confirmed": sum(1 for d in diagrams if d.get("confirmed")),
        },
    }


def _variations_for(span: List[Node], offset_parent: Node) -> List[dict]:
    variations = []
    parents = [offset_parent] + span[:-1]
    for index, (parent, main_child) in enumerate(zip(parents, span)):
        for alt in parent.children:
            if alt is main_child or alt.is_null:
                continue
            line = [n for n in _line_from(alt) if not n.is_null]
            note = " \u2026 ".join(t for t in (alt.lead_in, line[-1].comment if line else "") if t).strip()
            variations.append({
                "at_move_index": index,
                "trigger_move": main_child.san,
                "moves": [n.san for n in line],
                "note": note or None,
                "validated": True,
            })
    return variations


def _legacy_positions(result: BuildResult) -> List[dict]:
    positions: List[dict] = []
    seen: Dict[str, bool] = {}

    for record in result.diagrams:
        el = record.element
        game, node = record.game, record.node
        fen = _diagram_fen(record)
        relation = "duplicate" if el.placement in seen else "new"
        seen[el.placement] = True

        span: List[Node] = []
        note: Optional[str] = None
        if game is not None and node is not None:
            note = node.comment or node.lead_in or None
            if node.is_main or node.parent is None:
                for nxt in game.main_line:
                    if nxt.ply <= node.ply:
                        continue
                    span.append(nxt)
                    if nxt.diagrams:
                        break
            else:
                span = [n for n in _line_from(node)[1:] if not n.is_null]

        confirmed = record.role in ("checkpoint", "start")
        main_moves = [
            {
                "san": n.san,
                "original": n.original or n.san,
                "validated": True,
                "repaired": n.repaired,
                "comment": n.comment or None,
            }
            for n in span
        ]
        positions.append({
            "page": el.page,
            "diagramindex": el.index,
            "fen": fen,
            "confidence": round(float(el.confidence), 4),
            "annotation": note,
            "relation": relation,
            "chapter_title": game.title if game is not None else None,
            "moves": [m["san"] for m in main_moves],
            "main_line": {"moves": main_moves, "fen_confirmed": confirmed},
            "variations": (
                _variations_for(span, node)
                if span and node is not None and (node.is_main or node.parent is None)
                else []
            ),
            "continuity": game.continuity if game is not None else "full",
            "gap_reason": game.gap_reason if game is not None else None,
            "active_color": fen.split(" ")[1],
            "fen_confirmed": confirmed,
        })
    return positions


def export_book_pages(result: BuildResult, pages: Dict[int, List[Element]]) -> List[dict]:
    linked = {}
    for game in result.games:
        content_index = 0
        for block in game.blocks:
            segments = _block_segments(block, source_text=True)
            element = block.diagram.element if block.diagram else block.paragraph
            if element is not None:
                linked.setdefault(id(element), []).append((block.offset, [
                    {**segment, "game_id": game.index, "content_index": content_index + index}
                    for index, segment in enumerate(segments)
                ]))
            content_index += len(segments)

    book_pages = []
    for page, elements in pages.items():
        content = []
        for element in elements:
            if id(element) in linked:
                parts = [part for _, part in sorted(linked[id(element)], key=lambda item: item[0])]
                for part in parts[:-1]:
                    content.extend(segment for segment in part if segment["type"] != "break")
                content.extend(parts[-1])
            elif isinstance(element, DiagramElement):
                content.append({
                    "type": "diagram", "fen": f"{element.placement} w - - 0 1",
                    "page": page, "index": element.index, "source": element.source,
                })
            else:
                content.extend([
                    {"type": "heading" if element.heading_hint else "text", "text": element.text},
                    {"type": "break", "page": page},
                ])
        book_pages.append({"page": page, "content": content})
    return book_pages


def export_study(result: BuildResult, meta: Optional[dict] = None) -> dict:
    games = [_game_dict(g) for g in result.games]
    totals = {
        key: sum(g["stats"][key] for g in games)
        for key in ("moves_in_text", "moves_placed", "unplaced", "main_moves", "variation_moves", "repaired")
    }
    totals["moves_in_text"] += len(result.orphan_moves)
    totals["unplaced"] += len(result.orphan_moves)

    summary = {
        "games": sum(1 for g in games if g["kind"] != "position"),
        "positions": sum(1 for g in games if g["kind"] == "position"),
        "diagrams": len(result.diagrams),
        "diagrams_confirmed": sum(1 for d in result.diagrams if d.role in ("checkpoint", "start")),
        "main_line_in_bold": result.bold_mode,
        "orphan_moves": list(result.orphan_moves),
        **totals,
        **(meta or {}),
    }
    return {"games": games, "positions": _legacy_positions(result), "summary": summary}
