"""Stands in for the agent that learns to use the old program of the tests."""

from copy import copy
from typing import ClassVar

from ghostapi.bridge import Answer
from ghostapi.explore import FIXED, KEY, LIST_DONE
from ghostapi.learn import ByEye, Meaning
from ghostapi.llm import Asks, Usage
from ghostapi.remarks import Judgements


def order(customer, reference, day, *lines):
    items = [{"item": item, "quantity": quantity, "unit_price": price} for item, quantity, price in lines]
    return {"customer": customer, "reference": reference, "date": day, "lines": items}


EXAMPLES = [
    order("C101", "R-1", "2026-12-14", ("Brake pads", 2, "145.50"), ("Labour", 3, "60.00")),
    order("C102", "R-2", "2026-12-15", ("Oil filter", 4, "9.95")),
    order("C103", "R-3", "2026-12-17", ("Tyre", 4, "521.00"), ("Valve", 5, "1.25"), ("Labour", 1, "60.00")),
]
WANTED = {k: v for k, v in order("C107", "", "2026-12-20", ("Air filter", 3, "41.20"), ("Bulb", 12, "2.35")).items()
          if k != "reference"}  # fmt: skip


def take(to, printed=None, table=None, always=None):
    return {"to": to, "printed": printed, "table": table, "always": always}


class Clerk(Asks):
    """Answers like an agent that reads the question under the screen."""

    connects: ClassVar = {  # what an agent says about the program of the clinic and the old program
        "page": [take("customer", "customer_name", "customers"), take("date", "invoice_date")],
        "lines": [take("item", "lines.description"), take("quantity", "lines.quantity"),
                  take("unit_price", "lines.unit_price")],
    }  # fmt: skip

    def __init__(self):
        self.usage = Usage()

    def copy(self):
        other = copy(self)
        other.usage = Usage()
        return other

    def answers(self, shape, messages, effort, temperature, count):
        if shape is ByEye:
            return [ByEye(values=[])] * count
        if issubclass(shape, Judgements):
            texts = messages[-1]["content"].split("\n")[1:]
            entry = {"rule": 0, "steers": False, "effect": "no effect", "reason": "goods"}
            return [
                Judgements.model_validate({"texts": [{"number": n, **entry} for n in range(1, len(texts) + 1)]})
            ] * count
        if shape is Answer:
            return [Answer.model_validate(self.connects)] * count
        return [self.layout() if shape is Meaning else shape(asks="", **self.move(messages))] * count

    def move(self, messages):
        job, question = messages[0]["content"], messages[-1]["content"]
        again = "print one invoice again" in job
        at = question.rpartition("The program waits")[2]
        values = {"'Customer'": "customer", "'Reference'": "reference", "'Date'": "date", "'Invoice'": "number",
                  "'Item'": "line 1 item", "'Qty'": "line 1 quantity", "'Price'": "line 1 unit_price"}  # fmt: skip
        if "'Choice'" in at:
            choice = "9" if "You have finished" in job else "2" if again else "1"
            return {"fill": FIXED, "text": choice, "key": "enter"}  # wrong on purpose: this menu takes no Enter
        if "(Y/N)" in at:
            return {"fill": FIXED, "text": "Y", "key": "enter"}
        if LIST_DONE in question:
            return {"fill": KEY, "text": "", "key": "enter"}
        return {"fill": next(v for k, v in values.items() if k in at), "text": "", "key": "enter"}

    def layout(self):
        columns = [("Item", "item", "text"), ("Qty", "quantity", "number"), ("Price", "unit_price", "money"),
                   ("Amount", "amount", "money")]  # fmt: skip
        labels = [("No.", "invoice_number", "code"), ("Customer:", "customer_id", "code"), ("Our ref:", "ref", "code"),
                  ("Date:", "invoice_date", "date"), ("Total due:", "total", "money")]  # fmt: skip
        return Meaning.model_validate({
            "document": "invoice", "blocks": [],
            "columns": [{"heading": h, "name": n, "kind": k, "free_text": False} for h, n, k in columns],
            "labels": [{"label": text, "column": None, "prefix": "", "name": n, "kind": k, "free_text": False}
                       for text, n, k in labels],
        })  # fmt: skip


class CarelessClerk(Clerk):
    """Adds a line that nobody asked for, until it hears that this does not work."""

    def move(self, messages):
        extra = [] if "did not work" in messages[0]["content"] else getattr(self, "extra", ["X", "1", "1.00"])
        if extra and LIST_DONE in messages[-1]["content"]:
            text, *self.extra = extra
            return {"fill": FIXED, "text": text, "key": "enter"}
        return super().move(messages)
