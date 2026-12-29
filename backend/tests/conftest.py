import threading

import pytest
from clerk import EXAMPLES, Clerk
from old_program import OldProgram

from ghostapi import enter, terminal
from ghostapi.capture import page_from_job
from ghostapi.practice import Way, practise
from ghostapi.terminal import Terminal


@pytest.fixture(scope="session")
def hurry():
    """The old program of the tests answers at once, so nobody has to wait for it as long as for a real one."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(terminal, "QUIET", 0.08)
        patch.setattr(terminal, "ARRIVED", 0.01)
        patch.setattr(terminal, "MOST", 0.6)
        patch.setattr(enter, "PAUSE", 0)
        yield


def learn(clerk: Clerk) -> Way:
    paper: list[bytes] = []
    came = threading.Event()
    program = OldProgram(lambda job: (paper.append(job), came.set()))

    def next_page(seconds):
        if not paper and not came.wait(seconds):
            return None
        came.clear()
        return page_from_job(paper.pop(0))

    try:
        return practise(clerk, lambda: Terminal(program.address), next_page, "invoice", "", "", EXAMPLES)
    finally:
        program.stop()


@pytest.fixture(scope="session")
def way(hurry) -> Way:
    return learn(Clerk())
