import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path

import pytest

from ghostapi import capture
from ghostapi.capture import BadJob, PrinterServer, page_from_job
from ghostapi.page import from_pdf, phrases

SLIP = b"\x1b@\x1bE  CITY CLINIC\x1bF\r\n\r\nNo. 118   Total:   42.50\r\n----------------\r\n\x0c"


def test_line_printer_codes_are_not_text():
    page = page_from_job(SLIP)
    assert [w.text for w in page.words] == ["CITY", "CLINIC", "No.", "118", "Total:", "42.50"]


def test_bold_by_printing_twice_is_read_once():
    assert [w.text for w in page_from_job(b"TOTAL 9.00\rTOTAL 9.00\n").words] == ["TOTAL", "9.00"]


def test_a_character_nobody_can_see_is_not_read():
    words = page_from_job("INV-\u200b42 \u200e \x1a".encode()).words
    assert [w.text for w in words] == ["INV-42"]


def test_dos_letters_are_decoded():
    assert page_from_job("Müller 5.00 £".encode("cp437")).words[0].text == "Müller"


@pytest.mark.skipif(not shutil.which("gs"), reason="needs Ghostscript")
def test_postscript_is_read_with_positions():
    job = b"%!PS\n/Courier findfont 12 scalefont setfont 72 700 moveto (Total: 42.50) show showpage\n"
    words = page_from_job(job).words
    assert [w.text for w in words] == ["Total:", "42.50"]
    assert words[0].x0 == pytest.approx(72, abs=1)


@pytest.mark.parametrize("job", [b"%PDF-1.7 broken", b"   \n\n ", b"%!PS\nthis is not postscript"])
def test_damaged_jobs_are_refused(job):
    with pytest.raises(BadJob):
        page_from_job(job)


HUNGRY = b"%!\n/a 100000 array def 0 1 99999 { a exch 60000 string put } for showpage"


@pytest.mark.skipif(not shutil.which("gs"), reason="needs Ghostscript")
def test_a_hostile_job_cannot_take_the_memory_of_the_server():
    with pytest.raises(BadJob, match="could not read"):  # out of memory, long before the time is over
        page_from_job(HUNGRY)
    assert page_from_job(SLIP).words  # and the printer goes on


@pytest.mark.skipif(not shutil.which("gs"), reason="needs Ghostscript")
def test_a_job_that_never_ends_is_stopped_with_everything_it_started(monkeypatch):
    def running() -> set[str]:
        return set(subprocess.run(["pgrep", "-x", "gs"], capture_output=True, text=True).stdout.split())

    monkeypatch.setattr(capture, "PATIENCE", 2)
    before = running()
    with pytest.raises(BadJob, match="took too long"):
        page_from_job(b"%!\n{ } loop")
    time.sleep(0.2)
    assert not running() - before


def test_the_printer_takes_one_job_per_connection():
    jobs, arrived = [], threading.Event()
    server = PrinterServer(lambda data: (jobs.append(data), arrived.set()), port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with socket.create_connection(server.server_address) as client:
        client.sendall(SLIP)
    assert arrived.wait(5)
    server.shutdown()
    server.server_close()
    assert jobs == [SLIP]


def test_one_space_joins_words_and_two_separate_columns():
    line = page_from_job(b"See you in May  Total\n").lines[0]
    assert [[w.text for w in group] for group in phrases(line)] == [["See", "you", "in", "May"], ["Total"]]


def test_a_currency_sign_from_another_font_stays_with_its_amount():
    """GnuCash prints the rupee sign in a font of its own, a little lower and with another 14th digit in its size."""
    # The fonts themselves are cut out of the file, because only their measures matter here.
    page = from_pdf(Path(__file__).with_name("rupees.pdf").read_bytes())
    lines = [" ".join(w.text for w in line) for line in page.lines]
    assert "Net Price ₹1,928.66" in lines
    assert "Tax ₹347.16" in lines
    assert not any(w.text == "₹" for w in page.words)
