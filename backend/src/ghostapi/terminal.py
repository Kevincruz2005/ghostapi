"""A text terminal, which is what the oldest programs expect at the other end of the line."""

import socket
import time
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass

import pyte

ROWS, COLUMNS = 24, 80
QUIET = 0.25  # seconds without a sign after which a program has nothing more to say
ARRIVED = 0.03  # the same if the cursor is already where it should be
MOST = 3.0  # seconds to wait for a program in any case


class LineDropped(Exception):
    """The program at the other end is gone."""


@dataclass(frozen=True)
class Field:
    """The place where the cursor waits, and what the program has put there already."""

    row: int
    column: int
    width: int
    shown: str


@dataclass(frozen=True)
class Screen:
    lines: tuple[str, ...]
    row: int
    column: int

    @property
    def cursor(self) -> tuple[int, int]:
        return self.row, self.column

    @property
    def title(self) -> str:
        """The words of the first line that has any. Numbers in it can be a date or a clock."""
        first = next((line for line in self.lines if line.strip()), "")
        return " ".join(word for word in first.split() if not any(c.isdigit() for c in word))

    def field(self) -> Field | None:
        """Old programs draw a field as [    ] or ____. Its width is the most that can be typed."""
        line = self.lines[self.row]
        left, right = line.rfind("[", 0, self.column + 1), line.find("]", self.column)
        if left >= 0 and right >= 0 and "]" not in line[left : self.column]:
            return Field(self.row, self.column, right - self.column, line[self.column : right])
        blank = len(line[self.column :]) - len(line[self.column :].lstrip("_"))
        return Field(self.row, self.column, blank, " " * blank) if blank else None

    @property
    def label(self) -> str:
        """What is written between the field before this one and the cursor."""
        left = self.lines[self.row][: self.column]
        return " ".join(left[left.rfind("]") + 1 :].replace("[", " ").replace("_", " ").split())

    @property
    def heading(self) -> str:
        """The words above the cursor, which name the column in a list."""
        field = self.field()
        if not field:
            return ""
        for line in reversed(self.lines[: self.row]):
            above = line[max(0, field.column - 1) : field.column + field.width + 1]
            if any(c.isalpha() for c in above) and not set("[]") & set(line):
                return " ".join(word.strip("<>-") for word in above.split()).strip()
        return ""

    def text(self) -> str:
        return "\n".join(line.rstrip() for line in self.lines)


class Terminal:
    def __init__(
        self, address: tuple[str, int], watch: Callable[[Screen], None] = lambda screen: None, greeting: str = ""
    ):
        """`greeting` is sent first, for a terminal server that asks which program or company one wants."""
        self._line = socket.create_connection(address, 5)
        self._screen = pyte.Screen(COLUMNS, ROWS)
        self._stream = pyte.ByteStream(self._screen)
        self._watch = watch
        self.closed = False
        if greeting:
            self.send(f"{greeting}\n")

    def __enter__(self) -> "Terminal":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self._line.close()
        self.closed = True

    def hang_up(self) -> None:
        """Drop the line from another thread. Whoever is typing notices it as they would any other dropped line."""
        with suppress(OSError):
            self._line.shutdown(socket.SHUT_RDWR)

    def screen(self) -> Screen:
        cursor = self._screen.cursor
        return Screen(tuple(self._screen.display), cursor.y, min(cursor.x, COLUMNS - 1))

    def look(self, quiet: float | None = None, until: tuple[int, int] | None = None) -> Screen:
        """Wait until the program has nothing more to say. If the cursor is where it should be, a moment is enough."""
        end = time.monotonic() + MOST
        while not self.closed and time.monotonic() < end:
            arrived = until is not None and self.screen().cursor == until
            self._line.settimeout(ARRIVED if arrived else QUIET if quiet is None else quiet)
            try:
                data = self._line.recv(65536)
            except TimeoutError:
                if until is None or arrived:
                    break
                continue
            except OSError:
                data = b""
            if data:
                self._stream.feed(data)
            else:
                self.close()
        self._watch(self.screen())
        return self.screen()

    def send(self, keys: str) -> None:
        if self.closed:
            raise LineDropped("The program has ended")
        try:
            self._line.sendall(keys.encode())
        except OSError as error:
            self.close()
            raise LineDropped("The line to the program dropped") from error
