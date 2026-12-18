from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.schemas.study import StudyResponse
from app.services.pipeline_service import process_pdf_to_study


def movetext(game: dict, node_ids: list) -> str:
    nodes = {n["id"]: n for n in game["nodes"]}
    out = []
    for i, node_id in enumerate(node_ids):
        n = nodes[node_id]
        if n["is_null"]:
            out.append("(pass)")
            continue
        san = n["san"] + n["nag"] + ("*" if n["repaired"] else "")
        if n["color"] == "w":
            out.append(f"{n['move_number']}.{san}")
        else:
            out.append(f"{n['move_number']}...{san}" if i == 0 or nodes[node_ids[i - 1]]["is_null"] else san)
    return " ".join(out)


def line_from(game: dict, node_id: int) -> list:
    nodes = {n["id"]: n for n in game["nodes"]}
    line = [node_id]
    while nodes[line[-1]]["children"]:
        line.append(nodes[line[-1]]["children"][0])
    return line


def variations(game: dict):
    nodes = {n["id"]: n for n in game["nodes"]}
    found = []
    for n in game["nodes"]:
        for i, child_id in enumerate(n["children"]):
            child = nodes[child_id]
            if child["is_main"]:
                continue
            if i > 0 or n["is_main"]:
                found.append((n, child))
    return found


def plain_sans(text: str) -> list:
    text = re.sub(r"\d+\s*\.(\.\.)?", " ", text)
    return [t.rstrip("!?") for t in text.split() if t not in ("1-0", "0-1", "1/2-1/2", "*")]


def report(study: dict, limit_variations: int) -> None:
    s = study["summary"]
    print(f"pages={s['pages']} games={s['games']} bare positions={s['positions']} "
          f"moves placed={s['moves_placed']}/{s['moves_in_text']} repaired={s['repaired']} "
          f"diagrams confirmed={s['diagrams_confirmed']}/{s['diagrams']} "
          f"llm_calls={s['llm_calls']} ({s['llm_backend']}) elapsed={s['elapsed_s']}s")
    for warning in s["warnings"]:
        print(f"  ! {warning}")

    for game in study["games"]:
        nodes = {n["id"]: n for n in game["nodes"]}
        print(f"\n=== [{game['id']}] {game['kind'].upper()}: {game['title']}"
              + (f"  ({game['subtitle']})" if game["subtitle"] else "")
              + f"  pages {game['start_page']}-{game['end_page']}"
              + (f"  result {game['result']}" if game["result"] else ""))
        print(f"    start ({game['start_source']}): {game['start_fen']}"
              + ("" if game["side_to_move_known"] else "   [side to move not stated by the book]"))
        if game["gap_reason"]:
            print(f"    gap: {game['gap_reason']}")
        if game["kind"] == "position":
            continue
        st = game["stats"]
        print(f"    moves placed {st['moves_placed']}/{st['moves_in_text']}; main {st['main_moves']}, "
              f"side-line {st['variation_moves']}, repaired {st['repaired']}, "
              f"diagrams confirmed {st['diagrams_confirmed']}/{st['diagrams']}")
        print(f"    MAIN LINE: {movetext(game, game['main_line'])}")
        for node_id in game["main_line"]:
            for d in nodes[node_id]["diagrams"]:
                print(f"    diagram p{d['page']}#{d['index']} ({d['source']}) = position after "
                      f"{nodes[node_id]['label']}: {nodes[node_id]['fen']}")
        shown = 0
        for parent, child in variations(game):
            if shown >= limit_variations:
                print("    ...")
                break
            shown += 1
            line = line_from(game, child["id"])
            where = f"after {parent['label']}" if parent["parent"] is not None else "from the start"
            print(f"    VARIATION {where}: {movetext(game, line)}")
            note = " [moves] ".join(t for t in (child["lead_in"], nodes[line[-1]]["comment"]) if t)
            if note:
                print(f"        book text: {note[:200]}")
        for u in game["unresolved"]:
            print(f"    UNPLACED p{u['page']} {u['text']!r}: {u['reason']}  [{u['context'][:90]}]")
    for u in s["orphan_moves"]:
        print(f"UNPLACED (outside any game) p{u['page']} {u['text']!r}  [{u['context'][:90]}]")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the move and text extraction on a PDF and report the result.")
    parser.add_argument("pdf")
    parser.add_argument("--json", help="write the full StudyResponse here")
    parser.add_argument("--expect", help="SAN main line the first game must start with")
    parser.add_argument("--strict", action="store_true", help="fail if any move is unplaced")
    parser.add_argument("--variations", type=int, default=12, help="side lines to print per game")
    args = parser.parse_args()

    study = process_pdf_to_study(args.pdf)
    StudyResponse.model_validate(study)
    report(study, args.variations)
    if args.json:
        Path(args.json).write_text(json.dumps(study, ensure_ascii=False, indent=1))
        print(f"\nwrote {args.json}")

    status = 0
    if args.expect:
        games = [g for g in study["games"] if g["kind"] != "position"]
        nodes = {n["id"]: n for n in games[0]["nodes"]} if games else {}
        got = [nodes[i]["san"] for i in games[0]["main_line"]] if games else []
        want = plain_sans(args.expect)
        ok = got[: len(want)] == want
        print(f"\nEXPECTED MAIN LINE: {'MATCH' if ok else 'MISMATCH'} ({len(want)} plies checked)")
        if not ok:
            first = next((i for i, (a, b) in enumerate(zip(got, want)) if a != b), min(len(got), len(want)))
            print(f"  first difference at ply {first + 1}: got {got[first:first + 3]} want {want[first:first + 3]}")
            status = 1
    if args.strict and study["summary"]["unplaced"]:
        status = 1
    return status


if __name__ == "__main__":
    sys.exit(main())
