"""Decide whether a page may be acted on. Every reason to hold it is listed, in words a person can act on."""

from dataclasses import dataclass, field

from .laws import Law, check
from .page import Page
from .reader import Problem, Reader, Reading, apply
from .remarks import RemarkReader, free_texts, where_and_what


@dataclass
class Decision:
    reading: Reading
    problems: list[Problem] = field(default_factory=list)
    skip_rule: int | None = None  # an approved rule says that pages like this one are not filed

    @property
    def go(self) -> bool:
        return not self.problems and self.skip_rule is None


def decide(
    reader: Reader, laws: list[Law], page: Page, customers: set[str], remarks: RemarkReader | None = None,
    typed: frozenset[str] = frozenset(),
) -> Decision:  # fmt: skip
    """Read a page and look for any reason not to act on it. The agent is asked last, and only if code found none.

    A new customer is different: a person will file that page if the name is right, so they have to know the rest too.
    What GhostAPI has `typed` on request is no remark that somebody left on the page.
    """
    reading = apply(reader, page)
    decision = Decision(reading, [*reading.problems])
    if not decision.problems:
        decision.problems += check(laws, reading)
    if decision.problems:
        return decision
    decision.problems += unknown_customer(reading, customers)
    if remarks is None:
        return decision
    actions = {r.id: r.action for r in remarks.rules}
    judged = remarks.judge(reader.layout.document, free_texts(reading, reader.familiar, typed))
    for cell in reading.cells:
        verdict = judged.get(where_and_what(cell.name, cell.printed))
        if not verdict or verdict.effect == "no effect":
            continue
        if verdict.rule is None:
            message = f"'{cell.printed}': {verdict.reason}"
            decision.problems.append(Problem(f"remark {verdict.effect}", message, cell.words))
        elif actions[verdict.rule] == "skip":
            decision.skip_rule = verdict.rule
    return decision


def unknown_customer(reading: Reading, customers: set[str]) -> list[Problem]:
    cell = next((c for c in reading.cells if c.name == "customer_name"), None)
    if cell is None:
        return []
    if cell.printed not in customers:
        message = f"'{cell.printed}' is a new customer. Check the name before you file this page"
        return [Problem("unknown customer", message, cell.words)]
    return []
