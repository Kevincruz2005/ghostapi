"""Damage good pages on purpose and see what gets through.

This gives an honest answer to a question most software leaves open: which mistakes would it not notice? Every digit
of every value is changed in turn. A value is protected if the changed page is held.
"""

import random
from collections import defaultdict
from dataclasses import dataclass, replace

from .decide import decide
from .laws import Law
from .page import Page, Word
from .reader import Reader, apply
from .values import NUMERIC

TRIES = 4  # changes per value on each page


@dataclass
class Protection:
    name: str
    tried: int
    caught: int
    how: list[str]  # which kinds of check caught it


def altered(page: Page, word: Word, text: str) -> Page:
    return Page([replace(w, text=text) if w.id == word.id else w for w in page.words], page.width, page.height)


def misprints(page: Page, reader: Reader, chance: random.Random) -> list[tuple[str, Page]]:
    """Copies of a page in which one digit of one value is different."""
    words = {w.id: w for w in page.words}
    result = []
    for cell in apply(reader, page).cells:
        if cell.kind not in (*NUMERIC, "date", "code"):
            continue
        spots = [(words[i], k) for i in cell.words for k, c in enumerate(words[i].text) if c.isdigit()]
        for word, k in chance.sample(spots, min(TRIES, len(spots))):
            other = chance.choice([d for d in "0123456789" if d != word.text[k]])
            name = cell.name if cell.row is None else f"lines.{cell.name}"
            result.append((name, altered(page, word, word.text[:k] + other + word.text[k + 1 :])))
    return result


def protection(reader: Reader, laws: list[Law], pages: list[Page], customers: set[str]) -> list[Protection]:
    """For every value on these pages: how often a one-digit misprint would be noticed by code alone."""
    chance = random.Random(1)
    tried: dict[str, int] = defaultdict(int)
    caught: dict[str, int] = defaultdict(int)
    how: dict[str, set[str]] = defaultdict(set)
    for page in pages:
        for name, damaged in misprints(page, reader, chance):
            tried[name] += 1
            found = decide(reader, laws, damaged, customers)
            if found.problems:
                caught[name] += 1
                how[name].add(found.problems[0].kind)
    return [Protection(n, tried[n], caught[n], sorted(how[n])) for n in tried]
