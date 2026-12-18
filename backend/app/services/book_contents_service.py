import re
from collections import Counter

import fitz

_CONTENTS_TITLE = re.compile(
    r"^(?:table of contents|contents|spis treści|inhaltsverzeichnis|table des matières|índice|sumario)$",
    re.IGNORECASE,
)
_PART_TITLE = re.compile(
    r"^(?:part|book|część|księga|teil|band|partie|parte|libro)\s+(?:[IVXLCDM]+|\d+)(?:\b|\s|$)",
    re.IGNORECASE,
)
_CHAPTER_TITLE = re.compile(r"^(?:chapter|rozdział|kapitel|chapitre|capítulo|capitolo)\s+\d+\b", re.IGNORECASE)


def is_contents_heading(text):
    return bool(_CONTENTS_TITLE.fullmatch(" ".join(text.split())))


def _linked_contents(page, page_count, titles):
    lines = []
    for block in page.get_text("dict", flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES)["blocks"]:
        for line in block.get("lines", ()):
            text = " ".join("".join(span["text"] for span in line["spans"]).split())
            lines.append((fitz.Rect(line["bbox"]), text))
    lines.sort(key=lambda line: (line[0].y0, line[0].x0))
    if not any(is_contents_heading(label) for _, label in lines[:6]):
        return []

    links = sorted(
        (link for link in page.get_links() if link["kind"] == fitz.LINK_GOTO
         and 0 <= link.get("page", -1) < page_count),
        key=lambda link: (link["from"].y0, link["from"].x0),
    )
    targets = {link["page"] + 1 for link in links}
    if len(targets) < 2:
        return []

    entries = []
    for link in links:
        target = link["page"] + 1
        label = titles.get(target)
        if label is None:
            label = " ".join(page.get_textbox(link["from"] + (-1, -2, 1, 2)).split())
        if label and not any(entry[1]["page"] == target and entry[1]["title"] == label for entry in entries):
            entries.append((link["from"].y0, {"title": label, "page": target, "level": 1}))
    if not entries:
        return []

    for rect, label in lines:
        if not _PART_TITLE.match(label) or abs((rect.x0 + rect.x1) / 2 - page.rect.width / 2) >= page.rect.width * .08:
            continue
        if any(rect.intersects(link["from"]) for link in links):
            continue
        following = next((entry for y, entry in entries if y > rect.y1), None)
        if following is not None:
            entries.append((rect.y0, {"title": label, "page": following["page"], "level": 1, "group": True}))
    ordered = [entry for _, entry in sorted(entries, key=lambda pair: pair[0])]
    part = False
    for entry in ordered:
        if entry.get("group"):
            part = True
        elif part and _CHAPTER_TITLE.match(entry["title"]):
            entry["level"] = 2
        else:
            part = False
    return ordered


def extract_book_contents(doc, page_count):
    outline = [
        {"title": title.strip(), "page": page, "level": level}
        for level, title, page in doc.get_toc()
        if 1 <= page <= page_count and title.strip()
    ]
    if any(entry["level"] > 1 for entry in outline):
        return outline

    targets = Counter(entry["page"] for entry in outline)
    titles = {entry["page"]: entry["title"] for entry in outline if targets[entry["page"]] == 1}
    for index in range(min(page_count, 20)):
        page = doc[index]
        if not page.get_links():
            continue
        contents = _linked_contents(page, page_count, titles)
        if contents and (not outline or [
            (entry["page"], entry["title"]) for entry in contents if not entry.get("group")
        ] == [(entry["page"], entry["title"]) for entry in outline]):
            return contents
    return outline
