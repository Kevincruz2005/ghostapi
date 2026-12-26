"""Decide whether a page may be acted on. Every reason to hold it is listed, in words a person can act on."""

from dataclasses import dataclass, field

from .laws import Law, check
from .page import Page
from .reader import Problem, Reader, Reading, apply
from .remarks import RemarkReader, free_texts


@dataclass
class Decision:
    reading: Reading
    problems: list[Problem] = field(default_factory=list)

    @property
    def go(self) -> bool:
        return not self.problems


def decide(reader: Reader, laws: list[Law], page: Page, customers: set[str], remarks: RemarkReader) -> Decision:
    """Read a page and look for any reason not to act on it. The agent is asked last, and only if code found none."""
    reading = apply(reader, page)
    problems = [*reading.problems]
    if not problems:
        problems += check(laws, reading)
        problems += unknown_customer(reading, customers)
    if not problems:
        judged = remarks.judge(reader.layout.document, free_texts(reading))
        for cell in reading.cells:
            effect, reason = judged.get(cell.printed, ("no effect", "")) if cell.free_text else ("no effect", "")
            if effect != "no effect":
                problems.append(Problem(f"remark {effect}", f"'{cell.printed}': {reason}", cell.words))
    return Decision(reading, problems)


def unknown_customer(reading: Reading, customers: set[str]) -> list[Problem]:
    cell = next((c for c in reading.cells if c.name == "customer_name"), None)
    if cell is None:
        return [Problem("unknown customer", "The page names no customer")]
    if cell.printed not in customers:
        return [Problem("unknown customer", f"'{cell.printed}' is not in the receiving system", cell.words)]
    return []
