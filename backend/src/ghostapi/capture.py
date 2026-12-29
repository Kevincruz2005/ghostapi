"""Turn a raw print job into a page, and listen for print jobs like a network printer does.

Old programs print in one of three ways: plain text with a few control codes for a line printer, PostScript through a
printer driver, or PDF. All of them reach the socket below when the program prints to a "generic network printer".
"""

import logging
import multiprocessing
import os
import re
import resource
import shutil
import signal
import socketserver
import subprocess
import threading
from collections.abc import Callable
from contextlib import suppress
from multiprocessing.connection import Connection

from .page import Page, Word, from_pdf, plain

RAW_PORT = 9100  # where network printers have listened since the 1990s
LARGEST_JOB = 20_000_000  # bytes
CELL_WIDTH, CELL_HEIGHT = 7.2, 12.0  # points: ten characters and six lines to the inch
CONVERT_SECONDS = 10
PATIENCE = CONVERT_SECONDS + 5  # seconds for a whole job
MOST_MEMORY = 512 * 1024 * 1024  # bytes for each program that opens a job
AT_ONCE = 2  # jobs opened side by side, so that several hostile ones cannot add up
# Words get twice the cell width as font size, so one space joins words and two spaces separate columns.

log = logging.getLogger(__name__)

# Epson and HP control sequences: they set fonts and margins and print nothing.
CONTROL = re.compile(
    rb"\x1b[&(*)][^A-Z@]*[A-Z@]"  # PCL, such as ESC & l 0 O
    rb"|\x1b%-?\d+[A-Z][^\r\n]*"  # printer language switch
    rb"|\x1b[!3AJCNQ\-WSaklpqrtwx].|\x1b[@EFGH0-24MPTO]"  # ESC/P with and without a value
    rb"|[\x0e\x0f\x11-\x14]"  # wide, condensed and select codes
)


class BadJob(Exception):
    """The print job cannot be turned into a page."""


_turns = threading.BoundedSemaphore(AT_ONCE)
_processes = multiprocessing.get_context("forkserver")
_processes.set_forkserver_preload(["ghostapi.capture"])


def page_from_job(data: bytes) -> Page:
    """Open a job in a process of its own. A few bytes of PostScript or PDF can ask for any amount of memory or time."""
    if len(data) > LARGEST_JOB:
        raise BadJob("The print job is too large")
    with _turns:
        ours, theirs = _processes.Pipe()
        worker = _processes.Process(target=_open, args=(theirs,), daemon=True)
        worker.start()
        theirs.close()
        try:
            ours.send_bytes(data)
            if not ours.poll(PATIENCE):
                raise BadJob("The print job took too long")
            answer = ours.recv()
        except (EOFError, OSError) as error:  # the process was stopped
            raise BadJob("The print job needs too much memory") from error
        finally:
            if worker.pid:
                with suppress(ProcessLookupError):  # it has not come far enough to have a group
                    os.killpg(worker.pid, signal.SIGKILL)  # with the Ghostscript it may have started
            worker.kill()
            worker.join()
            ours.close()
    if isinstance(answer, str):
        raise BadJob(answer)
    return answer


def _open(pipe: Connection) -> None:
    os.setsid()  # a process group of its own, so that everything it starts can be stopped with it
    resource.setrlimit(resource.RLIMIT_AS, (MOST_MEMORY, MOST_MEMORY))  # Ghostscript inherits this
    try:
        answer = _read(pipe.recv_bytes())
    except BadJob as error:
        answer = str(error)
    except MemoryError:
        answer = "The print job needs too much memory"
    pipe.send(answer)


def _read(data: bytes) -> Page:
    start = data.lstrip(b"\x04\r\n\t \x00")
    if start.startswith(b"\x1b%-12345X"):  # a driver may wrap the job in printer commands
        found = re.search(rb"%PDF-|%!PS", start)
        start = start[found.start() :] if found else start
    try:
        if start.startswith(b"%PDF-"):
            page = from_pdf(start)
        elif start.startswith(b"%!"):
            page = from_pdf(_postscript_to_pdf(start))
        else:
            page = from_text(data)
    except (BadJob, MemoryError):
        raise
    except Exception as error:  # a PDF parser meets every kind of broken input here
        raise BadJob(f"The print job is damaged: {error}") from error
    if not page.words:
        raise BadJob("The page has no text. It may have been printed as a picture")
    return page


def from_text(data: bytes) -> Page:
    """Lay out line printer output on its grid. Overprinting, used for bold, is read once."""
    text = CONTROL.sub(b"", data).replace(b"\r\n", b"\n")
    decoded = text.decode("cp437" if _is_dos(text) else "utf-8", "replace").expandtabs(8)
    grid: dict[tuple[int, int], str] = {}
    row = column = 0
    for char in decoded:
        if char == "\n":
            row, column = row + 1, 0
        elif char == "\r":
            column = 0
        elif char == "\f":
            row, column = row + 3, 0
        elif char == "\b":
            column = max(0, column - 1)
        else:
            if char not in " _" or (row, column) not in grid:
                grid[row, column] = char
            column += 1
    words: list[Word] = []
    lines: dict[int, dict[int, str]] = {}
    for (row, column), char in grid.items():
        lines.setdefault(row, {})[column] = char
    for row, cells in sorted(lines.items()):
        line = "".join(cells.get(c, " ") for c in range(max(cells) + 1))
        for match in re.finditer(r"\S+", line):
            if not plain(match[0]):
                continue
            if not set(match[0]) <= set("-=_|+*─═│║┌┐└┘├┤┬┴┼╔╗╚╝╠╣╦╩╬░▒▓"):  # rules and boxes are not text
                x0, x1 = round(match.start() * CELL_WIDTH, 1), round(match.end() * CELL_WIDTH, 1)
                words.append(Word(len(words), plain(match[0]), x0, x1, (row + 1) * CELL_HEIGHT, 2 * CELL_WIDTH))
    height = max((w.y for w in words), default=0) + CELL_HEIGHT
    return Page(words, max([80 * CELL_WIDTH, *(w.x1 for w in words)]), height)


def _is_dos(text: bytes) -> bool:
    try:
        text.decode("utf-8")
        return False
    except UnicodeDecodeError:
        return True


def _postscript_to_pdf(data: bytes) -> bytes:
    """PostScript is a programming language, so it runs in Ghostscript's sandbox with a time limit."""
    ghostscript = shutil.which("gs")
    if not ghostscript:
        raise BadJob("Ghostscript is not installed, so PostScript jobs cannot be read")
    command = [ghostscript, "-q", "-dSAFER", "-dBATCH", "-dNOPAUSE", "-sDEVICE=pdfwrite", "-sOutputFile=-", "-"]
    try:
        done = subprocess.run(command, input=data, capture_output=True, timeout=CONVERT_SECONDS, check=False)
    except subprocess.TimeoutExpired as error:
        raise BadJob("The PostScript job took too long") from error
    if done.returncode or not done.stdout.startswith(b"%PDF-"):
        raise BadJob("Ghostscript could not read the PostScript job")
    return done.stdout


class _Connection(socketserver.StreamRequestHandler):
    timeout = 60

    def handle(self) -> None:
        data = self.rfile.read(LARGEST_JOB + 1)
        if data.strip():
            try:
                self.server.receive(data)  # type: ignore[attr-defined]
            except Exception:
                log.exception("print job was not accepted")


class PrinterServer(socketserver.ThreadingTCPServer):
    """A network printer. Every connection is one print job, as with any raw port 9100 printer."""

    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, receive: Callable[[bytes], object], host: str = "127.0.0.1", port: int = RAW_PORT):
        super().__init__((host, port), _Connection)
        self.receive = receive
