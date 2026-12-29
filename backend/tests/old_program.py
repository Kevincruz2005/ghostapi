"""A small program from another time, reached over a terminal line, with the habits that make such programs hard to use.

A field keeps what was in it unless every character is typed over. The next invoice number is only saved when somebody
leaves through the menu. If the number is taken, the program says so, saves nothing and prints the old invoice. Asked to
print an invoice that is not there, it prints a page with the head of another one.
"""

import contextlib
import socketserver
import threading
from collections.abc import Callable
from datetime import date
from decimal import Decimal


class Gone(Exception):
    pass


class OldProgram:
    def __init__(self, printer: Callable[[bytes], object], shared: bool = False):
        """If it is `shared`, the first line that is sent names a company, and each print job says for which it is."""
        self.printer, self.shared = printer, shared
        self.books: dict[int, dict] = {}
        self.printed: set[int] = set()
        self.stops_before_printing = False  # once, with the entry saved already
        self.next_number = 501
        self.refuse_customer = ""
        self.lines: list[Line] = []
        program = self

        class Handler(socketserver.BaseRequestHandler):
            def handle(self):
                line = Line(self.request)
                program.lines.append(line)
                with contextlib.suppress(Gone, OSError):
                    program.session(line)

        self.server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    @property
    def address(self) -> tuple[str, int]:
        return self.server.server_address[:2]

    def pull_the_plug(self) -> None:
        for line in self.lines:
            line.close()

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def session(self, line: "Line") -> None:
        while self.shared and (key := line.key()) != "\n":
            line.company += key
        number = self.next_number
        while True:
            line.clear("BILLING MENU", "1  New invoice", "2  Print again", "9  End")
            choice = line.field(6, 0, "Choice", " ", at_once=True)
            if choice == "1":
                number += self.new_invoice(line, number)
            elif choice == "2":
                self.print_again(line)
            elif choice == "9":
                self.next_number = number
                return line.close()

    def new_invoice(self, line: "Line", number: int) -> int:
        line.clear("NEW INVOICE")
        line.put(1, 40, f"No. {number:06}")
        entry: dict = {"lines": []}
        while True:
            entry["customer"] = line.field(2, 0, "Customer", " " * 6).strip()
            if entry["customer"] != self.refuse_customer:
                break
            line.put(20, 0, "No such customer")
        entry["reference"] = line.field(3, 0, "Reference", " " * 10).strip()
        entry["date"] = line.field(4, 0, "Date", date.today().strftime("%d/%m/%Y"))
        line.put(6, 0, " Item          Qty    Price")
        item = " " * 12
        for row in range(7, 13):
            item = line.field(row, 0, "", item)
            if not item.strip():
                break
            quantity = int(line.field(row, 14, "", "000") or 0)
            price = Decimal(line.field(row, 20, "", "0000.00"))
            entry["lines"].append((item.strip(), quantity, price))
        if line.field(15, 0, "Print and file (Y/N)", "Y").strip() != "Y":
            return 0
        if number in self.books:
            for record in range(3 * len(entry["lines"])):  # once for everything it cannot write
                line.put(20, 0, f"ERR 22 KEY EXISTS {number} {record}  hit Enter")
                line.key()
        else:
            self.books[number] = entry
            if self.stops_before_printing:
                self.stops_before_printing = False
                line.close()
                raise Gone
        self.printed.add(number)
        self.print(line, number, self.books[number])
        return 1

    def print_again(self, line: "Line") -> None:
        line.clear("PRINT AGAIN")
        number = int(line.field(2, 0, "Invoice", "000000"))
        if number in self.books and number not in self.printed:  # it was waiting for that, so it does not ask
            self.printed.add(number)
            self.print(line, number, self.books[number])
        elif line.field(3, 0, "Print it (Y/N)", " ").strip() == "Y":
            last = next(iter(self.books.values()), {"customer": "", "reference": "", "date": "", "lines": []})
            self.print(line, number, self.books.get(number) or {**last, "lines": []})

    def print(self, line: "Line", number: int, entry: dict) -> None:
        total = sum((q * p for _, q, p in entry["lines"]), Decimal(0))
        rows = [f"{item:<16}{quantity:>5}{price:>12}{quantity * price:>12}" for item, quantity, price in entry["lines"]]
        text = [f"INVOICE   No. {number}", f"Customer: {entry['customer']}", f"Our ref: {entry['reference']}",
                f"Date: {entry['date']}", "", "Item              Qty       Price      Amount", *rows,
                f"Total due:{total:>35}"]  # fmt: skip
        name = f'\x1b%-12345X@PJL JOB NAME="{line.company}"\r\n' if line.company else ""
        self.printer((name + "\r\n".join(text)).encode())


class Line:
    def __init__(self, connection):
        self.connection, self.company = connection, ""

    def close(self) -> None:
        with contextlib.suppress(OSError):
            self.connection.shutdown(2)

    def put(self, row: int, column: int, text: str) -> None:
        self.connection.sendall(f"\x1b[{row + 1};{column + 1}H{text}".encode())

    def clear(self, *lines: str) -> None:
        self.connection.sendall(b"\x1b[2J")
        for row, text in enumerate(lines):
            self.put(row, 0, text)

    def key(self) -> str:
        data = self.connection.recv(1)
        if not data:
            raise Gone
        return data.decode()

    def field(self, row: int, column: int, label: str, shown: str, *, at_once: bool = False) -> str:
        self.put(row, column, f"{label} [{shown}]" if label else f"[{shown}]")
        start = column + (len(label) + 2 if label else 1)
        text, here = list(shown), 0
        while True:
            self.put(row, start + here, "")
            key = self.key()
            if key == "\r":
                return "".join(text)
            if key.isprintable():
                text[here] = key
                self.put(row, start + here, key)
                if at_once:
                    return key
                here = min(here + 1, len(text) - 1)
