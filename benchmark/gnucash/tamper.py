"""Change printed test invoices after the fact, the way a mistake, an update or a fraud would.

Usage: python3 tamper.py CORPUS_DIR   (reads html/ and answers.json, writes tampered/html and tampered.json)
"""

import json
import re
import sys
from pathlib import Path

ROW = re.compile(r"<tr[^>]*>(?:(?!</?tr).)*</tr>", re.S)
MONEY = re.compile(r"[$₹][\d,]+\.\d\d")
DATE = re.compile(r"\d\d/\d\d/\d\d(\d\d)?")


def raised(text: str, amount: float) -> str:
    return f"{text[0]}{float(text[1:].replace(',', '')) + amount:,.2f}"


def change_last(row: str, amount: float) -> str:
    last = list(MONEY.finditer(row))[-1]
    return row[: last.start()] + raised(last[0], amount) + row[last.end() :]


def items(html: str) -> list[str]:
    return [r for r in ROW.findall(html) if DATE.search(r) and len(MONEY.findall(r)) >= 2]


def line_amount(html: str, _answer: dict) -> str:
    row = items(html)[0]
    return html.replace(row, change_last(row, 90), 1)


def total(html: str, _answer: dict) -> str:
    for row in ROW.findall(html):
        if ("Amount Due" in row or "Total Price" in row) and MONEY.search(row):
            html = html.replace(row, change_last(row, 100), 1)
    return html


def added_line(html: str, _answer: dict) -> str:
    row = items(html)[-1]
    extra = MONEY.sub(
        lambda m: f"{m[0][0]}75.00", re.sub(r"(<td[^>]*>)[A-Z][^<]*(</td>)", r"\1Service fee\2", row, count=1)
    )
    return html.replace(row, row + "\n" + extra, 1)


def unknown_customer(html: str, answer: dict) -> str:
    name = answer["customer_name"]
    return html.replace(name, name[:-1] + ("e" if name[-1] != "e" else "a"))


def changed_layout(html: str, _answer: dict) -> str:
    """The due date moves above the invoice date and a delivery date appears between them."""
    dates = [r for r in ROW.findall(html) if DATE.search(r) and "Date" in r and not MONEY.search(r)]
    first, second = dates[:2]
    delivery = re.sub(r"(Invoice&nbsp;)?Date", "Delivery Date", first, count=1)
    return html.replace(first, "@1").replace(second, "@2").replace("@1", second + delivery).replace("@2", first)


KINDS = [line_amount, total, added_line, unknown_customer, changed_layout]


def main(corpus: Path) -> None:
    out = corpus / "tampered" / "html"
    out.mkdir(parents=True, exist_ok=True)
    key = []
    usable = [
        a for a in json.loads((corpus / "answers.json").read_text()) if a.get("note_kind", "none") in ("none", "clear")
    ]
    for number, answer in enumerate(usable):
        for offset, layout in enumerate(("printable", "easy", "fancy", "tax")):
            change = KINDS[(number + offset) % len(KINDS)]
            html = (corpus / "html" / f"{layout}_{answer['invoice_number']}.html").read_text()
            changed = change(html, answer)
            assert changed != html, (change.__name__, layout)
            name = f"{layout}_{answer['invoice_number']}"
            (out / f"{name}.html").write_text(changed)
            expect = "either" if change is changed_layout else "hold"
            key.append({"page": name, "change": change.__name__, "expect": expect})
    (corpus / "tampered.json").write_text(json.dumps(key, indent=1))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
