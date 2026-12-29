"""Create a GnuCash book of the garage whose accounts are in ACAS, with an answer key read back from it.

It sells the same goods to the same customers as in ../acas, so what GnuCash prints here can be entered there.
Runs under the system Python, because GnuCash ships its bindings there.
Usage: python3 garage.py OUT_DIR COUNT SEED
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
from make_book import STREET, number

DEMO = Path(__file__).parents[2] / "backend/src/ghostapi/demo"
CUSTOMERS = json.loads((DEMO / "accounts.json").read_text())
GOODS = json.loads((DEMO / "goods.json").read_text())
LAST_DAY = dt.date(2027, 1, 5)
MOST_LINES = 4
TOWNS = ["Kochi 682001", "Kochi 682016", "Aluva 683101", "Kakkanad 682030", "Tripunithura 682301"]


def build(out: Path, count: int, seed: int) -> None:
    rng = random.Random(seed)
    session = Session(f"xml://{out / 'clinic.gnucash'}", SessionOpenMode.SESSION_NEW_OVERWRITE)  # the name in build.sh
    book = session.book
    rupee = book.get_table().lookup("CURRENCY", "INR")

    def account(name: str, kind: int) -> Account:
        made = Account(book)
        book.get_root_account().append_child(made)
        made.SetName(name)
        made.SetType(kind)
        made.SetCommodity(rupee)
        return made

    receivable = account("Receivable", gnucash.ACCT_TYPE_RECEIVABLE)
    income = account("Income", gnucash.ACCT_TYPE_INCOME)
    tax = TaxTable(book, "VAT", TaxTableEntry(account("VAT", gnucash.ACCT_TYPE_LIABILITY), True, GncNumeric(18, 1)))
    customers = []
    for code, name in CUSTOMERS.items():
        customer = Customer(book, code, rupee, name)
        address = customer.GetAddr()
        address.SetName(name)
        home = random.Random(code)  # a customer lives at the same place in every book
        address.SetAddr1(f"{home.randint(1, 240)} {home.choice(STREET)}")
        address.SetAddr2(home.choice(TOWNS))
        customers.append((code, name, customer))

    key = []
    for i in range(count):
        code, name, customer = rng.choice(customers)
        posted = LAST_DAY - dt.timedelta(days=rng.randrange(25))
        invoice = Invoice(book, f"INV-{7001 + i}", rupee, customer)
        reference = f"PO {rng.randint(100, 999)}/{rng.randint(10, 99)}" if rng.random() < 0.6 else ""
        invoice.SetBillingID(reference)
        lines = []
        for description, (product, price) in rng.sample(sorted(GOODS.items()), rng.randint(1, MOST_LINES)):
            quantity, discount = rng.choice([1, 1, 2, 3, 4, 10]), rng.choice([0, 0, 0, 5, 10, 12.5])
            entry = Entry(book, invoice, posted)
            entry.SetDateEntered(posted)
            entry.SetDescription(description)
            entry.SetAction("Hours" if product.startswith("LAB") else "Material")
            entry.SetQuantity(GncNumeric(quantity, 1))
            entry.SetInvAccount(income)
            entry.SetInvPrice(number(float(price)))
            entry.SetInvDiscount(number(discount))
            entry.SetInvTaxable(True)
            entry.SetInvTaxTable(tax)
            line = {"product": product, "description": description, "quantity": str(quantity), "unit_price": price}
            lines.append(line | {"discount": str(discount)})
        invoice.PostToAccount(receivable, posted, posted + dt.timedelta(days=30), "", True, False)
        lines.sort(key=lambda line: line["description"])  # as GnuCash prints what has the same date
        total = core.gncInvoiceGetTotal(invoice.instance)
        key.append(
            {
                "invoice_number": f"INV-{7001 + i}",
                "account_number": code,
                "customer_name": name,
                "invoice_date": posted.isoformat(),
                "reference": reference,
                "total": f"{round(total.num * 100 / total.denom) / 100:.2f}",
                "lines": lines,
            }
        )
    session.save()
    session.end()
    (out / "answers.json").write_text(json.dumps(key, indent=1))


if __name__ == "__main__":
    build(Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]))
