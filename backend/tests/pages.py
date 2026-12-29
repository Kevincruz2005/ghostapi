"""Small printed pages for tests, built from text on a grid like a line printer's."""

from ghostapi.page import Page, Word


def page(text: str) -> Page:
    words = []
    for row, line in enumerate(text.strip("\n").split("\n")):
        column = 0
        for part in line.split(" "):
            if part:
                words.append(Word(len(words), part, column * 6.0, (column + len(part)) * 6.0, 12.0 * (row + 1), 12.0))
            column += len(part) + 1
    return Page(words, 480, 800)


def invoice(number="A-1", customer="Asha Menon", day="25/03/2026", rows=(("Cleaning", 2, 40.0), ("X-ray", 1, 60.0)),
            total=None, note="", extra="") -> Page:  # fmt: skip
    return page(printed(number, customer, day, rows, total, note, extra))


def printed(number, customer, day, rows, total=None, note="", extra="") -> str:
    lines = [f"CITY CLINIC                 Invoice {number}", f"{customer:<28}Date: {day}", extra,
             "Item                 Qty      Price     Amount"]  # fmt: skip
    lines += [f"{name:<20} {qty:>3} {price:>10.2f} {qty * price:>10.2f}" for name, qty, price in rows]
    amount = sum(qty * price for _, qty, price in rows) if total is None else total
    lines += [f"Total {amount:>40.2f}", note, "Thank you"]
    return "\n".join(lines)
