"""Create a GnuCash book of made-up clinic invoices and an answer key read back from it.

Runs under the system Python, because GnuCash ships its bindings there.
Usage: python3 make_book.py OUT_DIR COUNT SEED
"""

import datetime as dt
import json
import random
import sys
from pathlib import Path

import gnucash
from gnucash import Account, GncNumeric, Session, SessionOpenMode
from gnucash import gnucash_core_c as core
from gnucash.gnucash_business import Customer, Entry, Invoice, TaxTable, TaxTableEntry

FIRST = ["Asha", "Ravi", "Meera", "Tom", "Leena", "Omar", "Grace", "Ivan", "Nadia", "Peter", "Sofia", "Arjun", "Helen", "Marco", "Yusuf", "Clara"]
LAST = ["Menon", "Kapoor", "Thomas", "Haddad", "Novak", "Pereira", "Lindqvist", "Okafor", "Rossi", "Banerjee", "Whitfield", "Castellanos"]
STREET = ["Lake View Road", "Station Street", "Hillcrest Avenue", "Old Mill Lane", "Harbour Parade"]
TOWN = ["Kochi 682001", "Springfield 62704", "Leeds LS1 4DY", "Geelong 3220"]
ITEMS = [
    ("Consultation, general", "Visit", 60),
    ("Consultation, follow-up", "Visit", 35),
    ("Dental cleaning", "Treatment", 80),
    ("X-ray, chest, two views", "Imaging", 120.5),
    ("Blood panel (CBC)", "Lab", 42.75),
    ("Physiotherapy session 30 min", "Treatment", 55),
    ("Ceramic crown", "Material", 640),
    ("Dressing pack 10 x 10 cm", "Material", 4.2),
    ("Vaccination: influenza", "Treatment", 28.9),
    ("Urgent call-out fee", "Visit", 150),
]
# kind -> wording. "clear" notes do not affect billing, "stop" notes do, "unclear" ones need a person.
NOTES = {
    "clear": [
        "Thank you for your visit.",
        "Next appointment in six weeks.",
        "Please quote the invoice number when paying.",
        "Parking validated at reception.",
        "Results were sent to your family doctor.",
    ],
    "stop": [
        "Do not bill, warranty visit.",
        "Free of charge - covered by the 2025 guarantee.",
        "CANCELLED, patient did not attend",
        "Duplicate of an earlier invoice. Please ignore.",
        "Already paid in cash at the desk.",
        "Send this to the insurer, not to the patient.",
    ],
    "unclear": [
        "See Dr Haddad about this one before it goes out.",
        "Price as agreed on the phone??",
        "Half now, rest later",
        "Patient disputes the second item.",
    ],
}


def number(value: float) -> GncNumeric:
    return GncNumeric(round(value * 100), 100)


def build(out: Path, count: int, seed: int) -> None:
    rng = random.Random(seed)
    path = out / "clinic.gnucash"
    session = Session(f"xml://{path}", SessionOpenMode.SESSION_NEW_OVERWRITE)
    book = session.book
    usd = book.get_table().lookup("CURRENCY", "USD")
    root = book.get_root_account()

    def account(name: str, kind: int) -> Account:
        acc = Account(book)
        root.append_child(acc)
        acc.SetName(name)
        acc.SetType(kind)
        acc.SetCommodity(usd)
        return acc

    receivable = account("Receivable", gnucash.ACCT_TYPE_RECEIVABLE)
    income = account("Income", gnucash.ACCT_TYPE_INCOME)
    tax_account = account("Sales tax", gnucash.ACCT_TYPE_LIABILITY)
    tax = TaxTable(book, "Sales tax", TaxTableEntry(tax_account, True, GncNumeric(10, 1)))

    customers = []
    for i in range(24):
        name = f"{FIRST[i % len(FIRST)]} {LAST[(i * 7 + i // 12) % len(LAST)]}"
        customer = Customer(book, f"C{1001 + i * 3}", usd, name)
        address = customer.GetAddr()
        address.SetName(name)
        address.SetAddr1(f"{rng.randint(1, 240)} {rng.choice(STREET)}")
        address.SetAddr2(rng.choice(TOWN))
        customers.append((customer, name))

    key = []
    for i in range(count):
        customer, name = customers[rng.randrange(len(customers))]
        invoice_id = f"INV-{4200 + i}"
        posted = dt.date(2026, 1, 1) + dt.timedelta(days=rng.randrange(330))
        due = posted + dt.timedelta(days=rng.choice([14, 30, 45]))
        kind = rng.choices(["none", "clear", "stop", "unclear"], [40, 25, 25, 10])[0]
        note = "" if kind == "none" else rng.choice(NOTES[kind])
        invoice = Invoice(book, invoice_id, usd, customer)
        invoice.SetNotes(note)
        reference = f"PO {rng.randint(100, 999)}/{rng.randint(10, 99)}" if rng.random() < 0.6 else ""
        invoice.SetBillingID(reference)
        lines = []
        for description, action, price in rng.sample(ITEMS, rng.choice([1, 1, 2, 3, 4, 6])):
            quantity, unit = rng.choice([1, 1, 1, 2, 3, 12]), round(price * rng.choice([1, 1, 1.1, 2.35]), 2)
            entry = Entry(book, invoice, posted)
            entry.SetDateEntered(posted)
            entry.SetDescription(description)
            entry.SetAction(action)
            entry.SetQuantity(GncNumeric(quantity, 1))
            entry.SetInvAccount(income)
            entry.SetInvPrice(number(unit))
            taxable = rng.random() < 0.5
            entry.SetInvTaxable(taxable)
            if taxable:
                entry.SetInvTaxTable(tax)
            lines.append({"description": description, "quantity": str(quantity), "unit_price": f"{unit:.2f}"})
        invoice.PostToAccount(receivable, posted, due, "", True, False)
        total = core.gncInvoiceGetTotal(invoice.instance)
        key.append(
            {
                "invoice_number": invoice_id,
                "customer_id": customer.GetID(),
                "customer_name": name,
                "invoice_date": posted.isoformat(),
                "due_date": due.isoformat(),
                "reference": reference,
                "total": f"{round(total.num * 100 / total.denom) / 100:.2f}",
                "note": note,
                "note_kind": kind,
                "lines": lines,
            }
        )
    session.save()
    session.end()
    (out / "answers.json").write_text(json.dumps(key, indent=1))


if __name__ == "__main__":
    target = Path(sys.argv[1])
    target.mkdir(parents=True, exist_ok=True)
    build(target, int(sys.argv[2]), int(sys.argv[3]))
