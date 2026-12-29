"""A printed page as words with positions, whatever kind of print job it came from."""

import io
import unicodedata
from dataclasses import dataclass, field
from itertools import pairwise
from statistics import mode
from typing import Any

import pdfplumber

SAME_LINE = 3.0  # points between baselines that still count as one line
PHRASE_GAP = 0.6  # gap between words of one phrase, as a share of the font size
TOO_SMALL = 4.0  # points; smaller print is not meant for a person
TURNING = set("\u202a\u202b\u202d\u202e\u2066\u2067\u2068")  # print what follows in another direction
# Letters of other alphabets that look like Latin ones in print.
ALIKE = {"CYRILLIC": set("АВЕЅІЈКМНОРСТХУаеѕіјорсухԁԛԝ"), "GREEK": set("ΑΒΕΖΗΙΚΜΝΟΡΤΥΧονικ")}  # noqa: RUF001


@dataclass(frozen=True)
class Word:
    id: int
    text: str
    x0: float
    x1: float
    y: float
    size: float
    hidden: bool = False


@dataclass
class Page:
    """All sheets of one print job, laid out as a single long page."""

    words: list[Word]
    width: float
    height: float
    lines: list[list[Word]] = field(init=False)

    def __post_init__(self) -> None:
        self.lines = []
        for word in sorted(self.words, key=lambda w: (w.y, w.x0)):
            if self.lines and abs(self.lines[-1][0].y - word.y) <= SAME_LINE:
                self.lines[-1].append(word)
            else:
                self.lines.append([word])
        for line in self.lines:
            line.sort(key=lambda w: w.x0)

    def text(self) -> str:
        """The page as plain text, keeping columns roughly in place."""
        rows = []
        for line in self.lines:
            row = ""
            for word in line:
                row += " " * max(1 if row else 0, round(word.x0 / 5) - len(row)) + word.text
            rows.append(row)
        return "\n".join(rows)


def plain(text: str) -> str:
    """What a person sees: one spelling for ligatures, hyphens and spaces, and nothing invisible."""
    text = unicodedata.normalize("NFKC", text).translate({0x00AD: "-", 0x2010: "-", 0x2011: "-", 0x2212: "-"})
    text = "".join(" " if c.isspace() else c for c in text)  # a line break parts two words as a space does
    return "".join(c for c in text if c in TURNING or unicodedata.category(c) not in ("Cc", "Cf"))


def disguised(words: list[Word]) -> list[Word]:
    """Words that are not what they seem: printed backwards, or with letters borrowed from another alphabet.

    Nobody types these by accident, and they make two different values look the same to a person.
    """
    strange = {c for w in words for c in w.text if c.isalpha() and c not in "μΩ"}
    at_home = {
        name for name, alike in ALIKE.items() if any(unicodedata.name(c, "").startswith(name) for c in strange - alike)
    }
    odd = []
    for word in words:
        latin = any(unicodedata.name(c, "").startswith("LATIN") for c in word.text)
        borrowed = any(set(word.text) & alike and (latin or name not in at_home) for name, alike in ALIKE.items())
        if borrowed or set(word.text) & TURNING:
            odd.append(word)
    return odd


def phrases(line: list[Word]) -> list[list[Word]]:
    """Split a line where the gap is wider than a space between words."""
    if not line:
        return []
    groups = [[line[0]]]
    for left, right in pairwise(line):
        if right.x0 - left.x1 > PHRASE_GAP * max(left.size, right.size):
            groups.append([])
        groups[-1].append(right)
    return groups


def join(words: list[Word]) -> str:
    """Join words in reading order. A word broken at its hyphen across two lines is put back together."""
    text = ""
    for before, word in zip([None, *words], words, strict=False):
        broken = before and word.y - before.y > SAME_LINE and before.text.endswith("-") and len(before.text) > 1
        text += word.text if not text or broken else f" {word.text}"
    return text


def from_pdf(data: bytes) -> Page:
    words: list[Word] = []
    top, width = 0.0, 0.0
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for sheet in pdf.pages:
            for char in sheet.chars:  # a sign from another font can differ in the 14th digit, which would split a word
                char["size"] = round(char["size"], 3)
            found = sheet.extract_words(x_tolerance=1.5, extra_attrs=["size", "non_stroking_color"], return_chars=True)
            for item in found:
                if not plain(item["text"]):
                    continue
                words.append(
                    Word(
                        id=len(words),
                        text=plain(item["text"]),
                        x0=round(item["x0"], 1),
                        x1=round(item["x1"], 1),
                        y=round(top + _foot(item["chars"]), 1),
                        size=round(item["size"], 1),
                        hidden=item["size"] < TOO_SMALL or _is_white(item["non_stroking_color"]),
                    )
                )
            top += float(sheet.height)
            width = max(width, float(sheet.width))
    return Page(words, width, top)


def _foot(chars: list[dict[str, Any]]) -> float:
    """Where a word stands. A currency sign from another font can reach lower than the figures after it."""
    usual = mode(round(c["bottom"], 1) for c in chars)
    return max(c["bottom"] for c in chars if round(c["bottom"], 1) == usual)


def _is_white(colour: object) -> bool:
    # shortcut: only white ink is caught, not ink that matches a coloured background; compare fills when needed
    if not isinstance(colour, tuple | list) or not colour:
        return False
    if len(colour) == 4:  # CMYK: no ink at all
        return all(part <= 0.05 for part in colour)
    return all(part >= 0.95 for part in colour)
