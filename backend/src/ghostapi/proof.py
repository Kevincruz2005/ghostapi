"""Whether a printed page shows exactly what someone wanted to have entered.

Which printed value belongs to which wanted value is not guessed from names. It is learned from practice entries: only a
value that was the same in all of them counts. The page that the program prints is made from what it has stored, so a
page that shows everything is proof, and a message on the screen is not.
"""

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from pydantic import BaseModel

from .laws import Law, check
from .reader import Reading
from .route import Wanted

WITNESSES = 2  # different values that have to agree before two names are linked


class Links(BaseModel):
    """For each wanted name the printed names that always showed the same value."""

    page: dict[str, list[str]] = {}
    line: dict[str, list[str]] = {}

    def unproven(self, wanted: Wanted) -> list[str]:
        """What is typed but never printed, so that no page can prove it."""
        rows = wanted.get("lines", [])
        return [n for n in wanted if n != "lines" and not self.page.get(n)] + [
            f"lines.{n}" for n in (rows[0] if rows else {}) if not self.line.get(n)
        ]


def same(wanted: Any, printed: Any) -> bool:
    """Programs leave a place empty for nothing, so nothing printed is the same as zero."""
    if printed is None:
        return wanted in (None, "") or _number(wanted) == 0
    if isinstance(printed, Decimal):
        return _number(wanted) == printed
    if isinstance(printed, date):
        return str(wanted) == printed.isoformat()
    return " ".join(str(wanted).split()) == " ".join(str(printed).split())


def _number(value: Any) -> Decimal | None:
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None


def link(entries: list[tuple[Wanted, Reading]]) -> Links:
    records = [(wanted, reading.record()) for wanted, reading in entries]
    lines = [pair for w, r in records for pair in zip(w.get("lines", []), _rows(r), strict=False)]
    return Links(page=_linked(records), line=_linked(lines))


def _rows(record: dict[str, Any]) -> list[dict[str, Any]]:
    return record.get("lines") or []


def _linked(pairs: list[tuple[dict[str, Any], dict[str, Any]]]) -> dict[str, list[str]]:
    wanted = dict.fromkeys(name for w, _ in pairs for name in w if name != "lines")
    printed = dict.fromkeys(name for _, r in pairs for name in r if name != "lines")
    found: dict[str, list[str]] = {}
    for name in wanted:
        given = {str(w[name]) for w, _ in pairs if w.get(name) not in (None, "") and _number(w[name]) != 0}
        if len(given) >= WITNESSES:
            found[name] = [p for p in printed if all(same(w.get(name), r.get(p)) for w, r in pairs)]
    return found


def differences(wanted: Wanted, reading: Reading, links: Links, laws: list[Law]) -> list[str]:
    """Everything that keeps this page from being proof. An empty list is proof.

    Sums may be a cent off here. What was typed is compared by itself, and how a program rounds is its own business.
    """
    laws = [law.model_copy(update={"exact": False}) for law in laws]
    problems = [p.message for p in reading.problems] + [d.message for d in check(laws, reading)]
    record = reading.record()
    rows, lines = _rows(record), wanted.get("lines", [])
    if len(rows) != len(lines):
        problems.append(f"{len(lines)} lines were typed and {len(rows)} are printed")
    for name, places in links.page.items():
        problems += [
            f"{name} was typed as '{wanted[name]}' and printed as {_told(record.get(p))}"
            for p in places if name in wanted and not same(wanted[name], record.get(p))
        ]  # fmt: skip
    for number, (line, row) in enumerate(zip(lines, rows, strict=False), 1):
        problems += [
            f"{name} in line {number} was typed as '{line[name]}' and printed as {_told(row.get(p))}"
            for name, places in links.line.items() for p in places
            if name in line and not same(line[name], row.get(p))
        ]  # fmt: skip
    return problems


def _told(value: Any) -> str:
    return "nothing" if value is None else f"'{value}'"


def about(wanted: Wanted, reading: Reading, links: Links, name: str) -> bool:
    """Whether the page carries this one value, such as the reference that only this request has."""
    record = reading.record()
    return any(same(wanted[name], record.get(p)) for p in links.page.get(name, []))
