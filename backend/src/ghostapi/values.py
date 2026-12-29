"""Typed values that can be read from print and printed back.

A sample rarely settles how a program writes its values: 03/04/26 is a date in April or in March.
So every notation that still fits all the evidence is kept. A value counts as read only when every
remaining notation that could have printed it agrees on what it means.
"""

import re
from collections.abc import Iterable
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel

Kind = Literal["text", "code", "date", "number", "money", "percent"]
Value = str | date | Decimal | None
Negative = Literal["-x", "(x)", "x-"]
NUMERIC: tuple[Kind, ...] = ("number", "money", "percent")

LONG_MONTHS = [date(2000, m, 1).strftime("%B") for m in range(1, 13)]
MONTHS = [name[:3] for name in LONG_MONTHS]
DATE_PARTS = {
    "dd": r"(?P<d>\d\d)", "d": r"(?P<d>[1-9]\d?)", "mm": r"(?P<m>\d\d)", "m": r"(?P<m>[1-9]\d?)",
    "yyyy": r"(?P<y>\d{4})", "yy": r"(?P<y>\d\d)", "mon": r"(?P<m>[A-Z][a-z]{2})", "MON": r"(?P<m>[A-Z]{3})",
    "month": r"(?P<m>[A-Z][a-z]{2,8})",
}  # fmt: skip
DATE_ORDERS = [
    f"{day}{sep}{month}{sep}{year}" if order == "dmy" else f"{month}{sep}{day}{sep}{year}"
    for order in ("dmy", "mdy") for day, month in (("dd", "mm"), ("d", "m"))
    for year in ("yyyy", "yy") for sep in "/-."
] + [
    "yyyy-mm-dd", "yyyy/mm/dd", "yy/mm/dd", "yy-mm-dd", "dd-mon-yyyy", "dd-mon-yy", "dd mon yyyy", "d mon yyyy",
    "dd-MON-yyyy", "dd-MON-yy", "dd MON yyyy", "d MON yyyy", "d-mon-yyyy", "mon d, yyyy",
    "mon dd, yyyy", "month d, yyyy", "d month yyyy", "dd month yyyy", "month dd, yyyy",
]  # fmt: skip


class Notation(BaseModel, frozen=True):
    """One way of writing a value. For dates only `date` is set."""

    date: str = ""
    before: str = ""
    after: str = ""
    group: str = ""
    indian: bool = False
    point: str = "."
    places: int | None = 0  # None: as many decimals as the value happens to have
    negative: Negative = "-x"


class Ambiguous(Exception):
    """More than one meaning is still possible."""

    def __init__(self, text: str, meanings: list[Value]):
        super().__init__(f"'{text}' could mean {' or '.join(str(m) for m in meanings)}")
        self.text, self.meanings = text, meanings


class Unreadable(Exception):
    """No known notation of this field prints this text."""


def candidates(kind: Kind, text: str) -> list[Notation]:
    """Every notation that would print exactly this text."""
    if kind == "date":
        options: Iterable[Notation] = (Notation(date=pattern) for pattern in DATE_ORDERS)
    elif kind in NUMERIC:
        options = _number_notations(text)
    else:
        return []
    return [n for n in options if prints(kind, n, text)]


def prints(kind: Kind, notation: Notation, text: str) -> bool:
    value = _parse(kind, notation, text)
    return value is not None and show(kind, notation, value) == text


def read(kind: Kind, notations: list[Notation], text: str) -> Value:
    if kind == "text":
        return text
    if kind == "code":
        if not text or " " in text:
            raise Unreadable(f"'{text}' is not a single code")
        return text
    meanings: list[Value] = []
    for notation in notations:
        value = _parse(kind, notation, text)
        if value is not None and value not in meanings and show(kind, notation, value) == text:
            meanings.append(value)
    if not meanings:
        raise Unreadable(f"'{text}' is not written the way this field was before")
    if len(meanings) > 1:
        raise Ambiguous(text, meanings)
    return meanings[0]


def show(kind: Kind, notation: Notation, value: Value) -> str:
    if isinstance(value, date):
        return _show_date(notation.date, value)
    if isinstance(value, Decimal):
        return _show_number(notation, value)
    return value or ""


def _parse(kind: Kind, notation: Notation, text: str) -> Value:
    return _parse_date(notation.date, text) if kind == "date" else _parse_number(notation, text)


def _split(pattern: str) -> list[str]:
    return re.findall(r"yyyy|yy|month|mon|MON|mm|m|dd|d|[^a-zMON]+", pattern)


def _parse_date(pattern: str, text: str) -> date | None:
    expression = "".join(DATE_PARTS.get(part, re.escape(part)) for part in _split(pattern))
    match = re.fullmatch(expression, text)
    if not match:
        return None
    month = match["m"]
    try:
        number = (
            int(month) if month.isdigit() else (LONG_MONTHS if "month" in pattern else MONTHS).index(month.title()) + 1
        )
        year = int(match["y"]) + (2000 if len(match["y"]) == 2 else 0)
        return date(year, number, int(match["d"]))
    except ValueError:
        return None


def _show_date(pattern: str, value: date) -> str:
    parts = {
        "dd": f"{value.day:02}", "d": str(value.day), "mm": f"{value.month:02}", "m": str(value.month),
        "yyyy": str(value.year), "yy": f"{value.year % 100:02}",
        "mon": MONTHS[value.month - 1], "MON": MONTHS[value.month - 1].upper(), "month": LONG_MONTHS[value.month - 1],
    }  # fmt: skip
    return "".join(parts.get(part, part) for part in _split(pattern))


PRINTED_NUMBER = re.compile(
    r"(?P<open>\(?)(?P<sign1>-?)(?P<before>[^\d(),-]*)(?P<sign2>-?)"
    r"(?P<digits>\d[\d.,' ]*?)(?P<after>[^\d,.'()-]*)(?P<close>\)?)(?P<sign3>-?)"
)


def _number_notations(text: str) -> Iterable[Notation]:
    match = PRINTED_NUMBER.fullmatch(text)
    if not match:
        return
    digits, before, after = match["digits"], match["before"], match["after"]
    styles: tuple[Negative, ...] = ("-x", "(x)", "x-")
    if match["open"]:
        styles = ("(x)",)
    elif match["sign3"]:
        styles = ("x-",)
    elif match["sign1"] or match["sign2"]:
        styles = ("-x",)
    for point in ".,":
        places = len(digits) - digits.rfind(point) - 1 if point in digits else 0
        for group in ("", ",", ".", " ", "'"):
            if group == point:
                continue
            for indian in (False, True) if group == "," else (False,):
                for style in styles:
                    yield Notation(before=before, after=after, group=group, indian=indian, point=point,
                                   places=places, negative=style)  # fmt: skip


def _parse_number(n: Notation, text: str) -> Decimal | None:
    negative = False
    if n.negative == "(x)" and text.startswith("(") and text.endswith(")"):
        text, negative = text[1:-1], True
    elif n.negative == "x-" and text.endswith("-"):
        text, negative = text[:-1], True
    elif n.negative == "-x" and text.startswith("-"):
        text, negative = text[1:], True
    if not (text.startswith(n.before) and text.endswith(n.after)):
        return None
    body = text[len(n.before) : len(text) - len(n.after)]
    if n.group:
        body = body.replace(n.group, "")
    if n.point != ".":
        if "." in body:
            return None
        body = body.replace(n.point, ".")
    if not re.fullmatch(r"\d+(\.\d+)?", body):
        return None
    return -Decimal(body) if negative else Decimal(body)


def _show_number(n: Notation, value: Decimal) -> str:
    places = max(0, -int(value.as_tuple().exponent)) if n.places is None else n.places
    whole, _, fraction = f"{abs(value):.{places}f}".partition(".")
    if n.group:
        head, tail = whole[:-3], whole[-3:]
        step = 2 if n.indian else 3
        groups = [head[max(0, i - step) : i] for i in range(len(head), 0, -step)][::-1]
        whole = n.group.join([*groups, tail])
    body = f"{n.before}{whole}{n.point + fraction if fraction else ''}{n.after}"
    if value >= 0:
        return body
    return {"-x": f"-{body}", "(x)": f"({body})", "x-": f"{body}-"}[n.negative]


def loose(kind: Kind, texts: list[str]) -> list[Notation]:
    """Notations for numbers whose decimals vary, such as 13.2 above 0.64. Money is never written like that."""
    if kind != "number":
        return []
    free = dict.fromkeys(n.model_copy(update={"places": None}) for text in texts for n in candidates(kind, text))
    return [n for n in free if all(prints(kind, n, t) for t in texts)]
