from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Optional, Sequence


UNICODE_PIECES = {
    "\u2654": "K", "\u2655": "Q", "\u2656": "R", "\u2657": "B", "\u2658": "N", "\u2659": "",
    "\u265a": "K", "\u265b": "Q", "\u265c": "R", "\u265d": "B", "\u265e": "N", "\u265f": "",
}

LATIN1_FIGURINES = {
    "\u00a2": "K",
    "\u00a3": "Q",
    "\u00a4": "N",
    "\u00a5": "B",
    "\u00a6": "R",
}

FIGURINE_FONT_RE = re.compile(r"fig|chess|schach|echecs|ajedrez", re.IGNORECASE)

LIGATURES = {
    "\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi", "\ufb04": "ffl",
}

_DASHES = "\u2010\u2011\u2012\u2013\u2014\u2212"
_DASH_CLASS = "-" + _DASHES

_FIGURINE_CONTEXT_RE = re.compile(
    "([" + "".join(LATIN1_FIGURINES) + "])(?=[a-h]?[1-8]?[x:]?[a-h][1-8])"
)


def is_figurine_font(font_name: str) -> bool:
    return bool(font_name and FIGURINE_FONT_RE.search(font_name))


def normalize_glyphs(text: str, figurine_font: bool = False) -> str:
    if not text:
        return ""

    out = []
    for ch in text:
        code = ord(ch)
        if figurine_font and 0xF000 <= code <= 0xF0FF:
            ch = chr(code - 0xF000)
        if ch in UNICODE_PIECES:
            out.append(UNICODE_PIECES[ch])
        elif figurine_font and ch in LATIN1_FIGURINES:
            out.append(LATIN1_FIGURINES[ch])
        elif ch in LIGATURES:
            out.append(LIGATURES[ch])
        elif ch == "\u2026":
            out.append("...")
        elif ch in ("\u00a0", "\u2007", "\u2009", "\u202f", "\t"):
            out.append(" ")
        elif ch in ("\u00ad", "\u200b", "\ufeff"):
            continue
        elif ch == "\u00d7":
            out.append("x")
        else:
            out.append(ch)
    result = "".join(out)

    if not figurine_font:
        result = _FIGURINE_CONTEXT_RE.sub(lambda m: LATIN1_FIGURINES[m.group(1)], result)
    return result


_CASTLE_LONG_RE = re.compile(r"(?<![\w-])[0Oo]-[0Oo]-[0Oo](?![\w-])")
_CASTLE_SHORT_RE = re.compile(r"(?<![\w-])[0Oo]-[0Oo](?![\w-])")


def to_scan_form(text: str) -> str:
    if not text:
        return ""
    table = {ord(d): "-" for d in _DASHES}
    table[ord("\u2020")] = "+"
    table[ord("\u2021")] = "#"
    scan = text.translate(table)
    scan = _CASTLE_LONG_RE.sub("O-O-O", scan)
    scan = _CASTLE_SHORT_RE.sub("O-O", scan)
    return scan


def normalize_notation(text: str, figurine_font: bool = False) -> str:
    return to_scan_form(normalize_glyphs(text, figurine_font=figurine_font))


_SUFFIX = r"(?P<suffix>!!|\?\?|!\?|\?!|!|\?)?"
_CHECK = r"(?P<check>\+\+|[+#])?"

_SAN_CORE = (
    r"(?P<san>"
    r"[O0o]\s?-\s?[O0o](?:\s?-\s?[O0o])?(?!\s?-\s?[O0o])"
    r"|[KQRBN]?[a-h][1-8][-x][a-h][1-8](?:=?[QRBN])?"
    r"|[KQRBN][a-h]?[1-8]?[x:]?[a-h][1-8]"
    r"|[a-h]x[a-h][1-8](?:=?[QRBN])?"
    r"|[a-h][1-8](?:=?[QRBN])?"
    r"|[a-h]x[a-h](?![a-h1-8])"
    r")"
)

_NUMBER = (
    r"(?:(?P<num>\d{1,3})\s?(?:(?P<bdots>\.\s?\.\.+|\.{2,}|\.?\s?\u2026)|(?P<wdot>\.))\s?"
    r"|(?P<num_plain>\d{1,3})\s(?=[KQRBNOa-h])"
    r"|(?P<ell>\.{2,}|\u2026)\s?)?"
)

_MOVE_RE = re.compile(
    r"(?<![A-Za-z0-9/=+#-])"
    + _NUMBER
    + _SAN_CORE
    + _CHECK
    + _SUFFIX
    + r"(?![A-Za-z0-9])(?!-[A-Za-z])"
)

_GARBLED_RE = re.compile(
    r"(?<![A-Za-z0-9/=+#-])"
    r"(?P<num>\d{1,3})\s?(?:(?P<bdots>\.\s?\.\.+|\.{2,}|\.?\s?\u2026)|(?P<wdot>\.))\s?"
    r"(?P<body>[A-Za-z0-9]{2,6})"
    + _CHECK
    + _SUFFIX
    + r"(?![A-Za-z0-9])(?!-[A-Za-z])"
)
_SAN_FULL_RE = re.compile(_SAN_CORE.replace("?P<san>", "?:") + r"$")
_MISREADS = {
    "l": "1", "I": "1", "i": "1", "Z": "2", "z": "2", "S": "5", "s": "5",
    "8": "B", "3": "B", "6": "b", "0": "Q",
}


def _is_garbled_move(body: str) -> bool:
    if _SAN_FULL_RE.match(body) or not any(ch in _MISREADS for ch in body):
        return False
    variants = [""]
    for ch in body:
        options = (ch, _MISREADS[ch]) if ch in _MISREADS else (ch,)
        variants = [v + o for v in variants for o in options]
    return any(_SAN_FULL_RE.match(v) for v in variants)


_RESULT_RE = re.compile(
    r"(?<![\w./-])(?P<result>1-0|0-1|1/2-1/2|\u00bd-\u00bd)(?![\w/-])"
)

_LABEL_RE = re.compile(r"^(?:[A-Za-z]\d{0,2}|\d{1,2})\)$")

_LAN_RE = re.compile(r"^([KQRBN]?)([a-h][1-8])[-x]([a-h][1-8])(?:=?([QRBN]))?$")

MAX_MOVE_NUMBER = 300


@dataclass
class MoveToken:
    start: int
    end: int
    san: str
    check: str = ""
    suffix: str = ""
    number: Optional[int] = None
    color: Optional[str] = None
    dotless: bool = False
    bold: bool = False
    text: str = ""

    @property
    def numbered(self) -> bool:
        return self.number is not None


@dataclass
class MarkToken:
    start: int
    end: int
    kind: str
    value: str = ""
    bold: bool = False


def _majority_bold(bold: Optional[Sequence[bool]], start: int, end: int) -> bool:
    if not bold or end <= start:
        return False
    window = bold[start:end]
    return sum(1 for b in window if b) * 2 > len(window)


def tokenize(text: str, bold: Optional[Sequence[bool]] = None) -> List[object]:
    if not text:
        return []
    scan = to_scan_form(text)
    tokens: List[object] = []
    taken: List[tuple] = []

    for m in _RESULT_RE.finditer(scan):
        tokens.append(
            MarkToken(
                start=m.start(),
                end=m.end(),
                kind="result",
                value=m.group("result").replace("1/2", "\u00bd"),
                bold=_majority_bold(bold, m.start(), m.end()),
            )
        )
        taken.append((m.start(), m.end()))

    def overlaps(a: int, b: int) -> bool:
        return any(a < e and s < b for s, e in taken)

    for m in _MOVE_RE.finditer(scan):
        if overlaps(m.start(), m.end()):
            continue
        number: Optional[int] = None
        color: Optional[str] = None
        dotless = False
        if m.group("num"):
            number = int(m.group("num"))
            color = "b" if m.group("bdots") else "w"
        elif m.group("num_plain"):
            number = int(m.group("num_plain"))
            color = "w"
            dotless = True
        elif m.group("ell"):
            color = "b"
        if number is not None and not (1 <= number <= MAX_MOVE_NUMBER):
            continue

        san = m.group("san").replace(":", "x")
        if san[0] in "O0o":
            san = re.sub(r"\s", "", san).upper().replace("0", "O")
        check = m.group("check") or ""
        if check == "++":
            check = "#"
        suffix = m.group("suffix") or ""

        if number is not None:
            prefix = f"{number}..." if color == "b" else f"{number}."
        elif color == "b":
            prefix = "..."
        else:
            prefix = ""
        san_start = m.start("san")
        tokens.append(
            MoveToken(
                start=m.start(),
                end=m.end(),
                san=san,
                check=check,
                suffix=suffix,
                number=number,
                color=color,
                dotless=dotless,
                bold=_majority_bold(bold, san_start, m.end()),
                text=f"{prefix}{san}{check}{suffix}",
            )
        )
        taken.append((m.start(), m.end()))

    for m in _GARBLED_RE.finditer(scan):
        if overlaps(m.start(), m.end()) or not _is_garbled_move(m.group("body")):
            continue
        number = int(m.group("num"))
        if not (1 <= number <= MAX_MOVE_NUMBER):
            continue
        color = "b" if m.group("bdots") else "w"
        check = "#" if m.group("check") == "++" else (m.group("check") or "")
        suffix = m.group("suffix") or ""
        body = m.group("body")
        tokens.append(
            MoveToken(
                start=m.start(),
                end=m.end(),
                san=body,
                check=check,
                suffix=suffix,
                number=number,
                color=color,
                bold=_majority_bold(bold, m.start("body"), m.end()),
                text=f"{number}{'...' if color == 'b' else '.'}{body}{check}{suffix}",
            )
        )
        taken.append((m.start(), m.end()))

    depth = 0
    label_ends = set()
    for idx, ch in enumerate(scan):
        if overlaps(idx, idx + 1):
            continue
        if ch in "([":
            depth += 1
            tokens.append(MarkToken(start=idx, end=idx + 1, kind="open"))
        elif ch in ")]":
            if depth == 0:
                label_ends.add(idx)
                continue
            depth -= 1
            tokens.append(MarkToken(start=idx, end=idx + 1, kind="close"))

    if label_ends:
        tokens = [
            t for t in tokens
            if not (
                isinstance(t, MoveToken)
                and not t.numbered
                and t.end in label_ends
                and _LABEL_RE.match(scan[t.start : t.end + 1])
            )
        ]

    tokens.sort(key=lambda t: (t.start, t.end))
    return tokens


def parse_lan(san: str):
    m = _LAN_RE.match(san or "")
    if not m:
        return None
    return m.group(1), m.group(2), m.group(3), m.group(4)
