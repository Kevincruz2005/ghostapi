"""Reads the invoices straight from the file of ACAS, which is a Berkeley DB btree with COBOL records.

So the truth about what was entered comes neither from GhostAPI nor from a printout.
"""

import struct
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

LEAF, LIVE = 5, 1  # kinds of a page and of an item on it


def records(path: Path) -> list[tuple[bytes, bytes]]:
    data = path.read_bytes()
    size = struct.unpack_from("<I", data, 20)[0]
    found: list[tuple[bytes, bytes]] = []
    for at in range(size, len(data), size):
        page = data[at : at + size]
        count, _, _, kind = struct.unpack_from("<HHBB", page, 20)
        if kind != LEAF:
            continue
        items = []
        for offset in struct.unpack_from(f"<{count}H", page, 26):
            length, state = struct.unpack_from("<HB", page, offset)
            items.append(page[offset + 3 : offset + 3 + length] if state & 0x7F == LIVE else b"")
        found += zip(items[::2], items[1::2], strict=True)
    return found


def packed(raw: bytes) -> Decimal:
    """COMP-3 with two places: two digits in each byte, and the sign at the end."""
    digits = raw.hex()
    return Decimal(int(digits[:-1])).scaleb(-2) * (-1 if digits[-1] == "d" else 1)


def text(raw: bytes) -> str:
    return raw.decode("latin-1").strip()


def invoices(path: Path) -> list[dict[str, Any]]:
    """Every invoice as it was asked for, with the fields of `wsinv.cob` in the sources of ACAS.

    The header says how many lines there are. ACAS never uses more, but a crash can leave some behind.
    """
    heads: dict[bytes, dict[str, Any]] = {}
    count = 0
    for key, value in sorted(records(path)):
        number, line = key[:8], key[9]
        if line == 0:
            days = struct.unpack_from("<i", value, 17)[0]
            heads[number] = {
                "account_number": text(value[10:17]),
                "date": str(date(1600, 12, 31) + timedelta(days=days)),
                "order": text(value[21:31]),
                "reference": text(value[32:42]),
                "shipping": packed(value[89:94]),
                "lines": [],
            }
            count = value[120]
        elif number in heads and line <= count:
            heads[number]["lines"].append({
                "product": text(value[10:23]),
                "codes": text(value[23:25]) + text(value[77:78]),
                "quantity": Decimal(struct.unpack_from("<h", value, 25)[0]),
                "description": text(value[28:60]),
                "unit_price": packed(value[65:70]),
                "discount": Decimal(struct.unpack_from(">H", value, 70)[0]).scaleb(-2),
            })  # fmt: skip
    return list(heads.values())


CODES = "a11"  # the two codes that belong on every line, as the colleague says


def same(wanted: dict[str, Any], held: dict[str, Any]) -> bool:
    """Does this invoice have every value that was asked for, and no line more?"""
    for name, value in held.items():
        if isinstance(value, list):
            asked = [line | {"codes": CODES} for line in wanted[name]]
            if len(asked) != len(value) or not all(map(same, asked, value)):
                return False
        elif (Decimal(str(wanted[name])) if isinstance(value, Decimal) else str(wanted[name])) != value:
            return False
    return True
