"""Are other documents than invoices, in other languages, read as well? Two made-up programs, 40 new pages each.

Usage: uv run --project ../backend python other_documents.py   (needs the GHOSTAPI_LLM_* settings)
"""

import random
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

from ghostapi.capture import page_from_job
from ghostapi.laws import check
from ghostapi.learn import learn
from ghostapi.llm import Model
from ghostapi.page import Page
from ghostapi.reader import Reading, apply

LEARN, TEST = 6, 40
Printed = tuple[str, set[str]]  # a page and the values that have to come out of it
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May")
PARTS = {
    "Schrauben M8 x 40": "0.12",
    "Dichtung DN50": "3.40",
    "Kugelhahn 1/2 Zoll": "18.90",
    "Hydraulikschlauch 2 m": "47.50",
}


def german(amount: Decimal) -> str:
    return f"{amount:,.2f}".translate(str.maketrans(",.", ".,"))


def delivery_note(rng: random.Random, number: int) -> Printed:
    customer = rng.choice(["Stadtwerke Ulm", "Hof Bergmann", "Autohaus Lenz", "Bäckerei Öztürk"])
    day, month = rng.randint(1, 28), rng.randint(1, 12)
    values, lines, total = {customer, str(70100 + number), f"2026-{month:02}-{day:02}"}, [], Decimal(0)
    for name, price in rng.sample(sorted(PARTS.items()), rng.randint(1, 4)):
        count = rng.choice([1, 4, 10, 25, 200, 1500])
        amount = count * Decimal(price)
        total += amount
        values |= {name, str(count), price, str(amount)}
        lines.append(f"{count:>6}  {name:<34}{german(Decimal(price)):>12}{german(amount):>14}")
    remark = rng.choice(["", "", "Bitte am Hintereingang abladen", "Rest folgt naechste Woche"])
    page = f"""\
Metallbau Krüger GmbH                               LIEFERSCHEIN
Kunde: {customer:<30} Nr.:   {70100 + number}
{"":37} Datum: {day:02}.{month:02}.2026

Menge   Artikel                                Einzelpreis        Betrag
{chr(10).join(lines)}

Summe EUR {german(total):>58}
{f"Hinweis: {remark}" if remark else ""}
Ware erhalten:"""
    return page, values | {str(total)} | ({remark} if remark else set())


def lab_report(rng: random.Random, number: int) -> Printed:
    patient, doctor = rng.choice(["Ruth Adler", "Sam Okoro", "Li Wen"]), rng.choice(["Haas", "Bose", "Lind"])
    day, month = rng.randint(1, 28), rng.randint(1, 5)
    tests = [
        ("Haemoglobin", f"{rng.uniform(11, 17):.1f}", "g/dL", "12.0-16.0"),
        ("Glucose", str(rng.randint(70, 180)), "mg/dL", "70-100"),
        ("Creatinine", f"{rng.uniform(0.5, 1.6):.2f}", "mg/dL", "0.60-1.20"),
    ]
    comment = rng.choice(["", "", "", "Sample slightly haemolysed"])
    page = f"""\
ST ANNE LABORATORY            REPORT
Patient  {patient:<20} Sample  S{8800 + number}
Taken    {day:02}-{MONTHS[month - 1]}-2026          Doctor  Dr {doctor}

Test             Result  Unit     Reference
{chr(10).join(f"{name:<16} {result:>6}  {unit:<8} {usual}" for name, result, unit, usual in tests)}

{f"Comment  {comment}" if comment else ""}
End of report"""
    values = {patient, doctor, f"S{8800 + number}", f"2026-{month:02}-{day:02}", *(v for t in tests for v in t)}
    return page, values | ({comment} if comment else set())


def missing(reading: Reading, values: set[str]) -> set[str]:
    """What the page says and the reading does not. A remark may keep its label, as in "Hinweis: Rest folgt"."""
    found = " | ".join(str(value) for cell in reading.cells for value in (cell.value, cell.printed))
    return {value for value in values if value not in found}


def digit_changed(rng: random.Random, page: str) -> str:
    """The page with another digit in its last amount."""
    place = rng.choice([i for i in range(page.rindex("Summe"), len(page)) if page[i].isdigit()])
    return page[:place] + rng.choice([d for d in "123456789" if d != page[place]]) + page[place + 1 :]


def run(name: str, make: Callable[[random.Random, int], Printed], altered: bool) -> str:
    rng = random.Random(name)
    printed = [make(rng, number) for number in range(LEARN + TEST)]

    def read(page: str) -> Page:
        return page_from_job(page.replace("\n", "\r\n").encode("cp437"))  # what a line printer gets

    model = Model.from_env()
    lesson = learn(model, [read(page) for page, _ in printed[:LEARN]])
    count = Counter[str]()
    for page, values in printed[LEARN:]:
        reading = apply(lesson.reader, read(page))
        held = reading.problems or check(lesson.laws, reading)
        count["held" if held else "wrong" if missing(reading, values) else "right"] += 1
        if altered:
            reading = apply(lesson.reader, read(digit_changed(rng, page)))
            count["caught"] += bool(reading.problems or check(lesson.laws, reading))
    changed = f"{count['caught']} of {TEST} changed totals held" if altered else "it has no sums to check"
    pages = f"{count['right']} pages right, {count['held']} held, {count['wrong']} wrong"
    return f"{name}: {pages}, {changed}. Learned with {model.usage.tokens} tokens"


if __name__ == "__main__":
    with ThreadPoolExecutor() as pool:
        jobs = [
            pool.submit(run, "German delivery note", delivery_note, True),
            pool.submit(run, "Lab report", lab_report, False),
        ]
        for job in jobs:
            print(job.result())
