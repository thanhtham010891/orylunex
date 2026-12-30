"""The text of a PDF file, read in a process of its own."""

import signal
import subprocess
import sys
from io import BytesIO

import pytest
from pdf_files import pdf
from pypdf import PdfReader, PdfWriter

from orylunex.attachments import pdf as parent
from orylunex.attachments import pdf_child
from orylunex.attachments.pdf import PdfPage, pdf_text
from orylunex.core.errors import InvalidError


def locked(password: str) -> bytes:
    writer, out = PdfWriter(clone_from=BytesIO(pdf("Secret"))), BytesIO()
    writer.encrypt(password, "owner", algorithm="AES-256")
    writer.write(out)
    return out.getvalue()


@pytest.fixture
def child(monkeypatch):
    """Runs `code` in place of the process that reads."""

    def use(code):
        real = parent.subprocess.run

        def run(_command, **options):
            return real([sys.executable, "-c", code], **options)

        monkeypatch.setattr(parent.subprocess, "run", run)

    return use


def test_the_pages_are_read_until_there_is_enough():
    file = pdf("One\nand more", "Two", "", "Four")
    assert pdf_text(file, 1, 10_000) == parent.PdfText(
        4, [PdfPage(1, "One\nand more"), PdfPage(2, "Two"), PdfPage(3, ""), PdfPage(4, "Four")]
    )
    assert [p.number for p in pdf_text(file, 2, 1).pages] == [2]
    assert pdf_text(file, 5, 1) == parent.PdfText(4, [])


def test_a_file_that_opens_without_asking_for_its_password_is_read():
    assert pdf_text(locked(""), 1, 10).pages == [PdfPage(1, "Secret")]


@pytest.mark.parametrize(
    ("file", "why"),
    [(locked("x"), "It opens only with a password"), (b"%PDF-1.7 and nothing", "It is damaged")],
)
def test_a_file_that_cannot_be_read_says_why(file, why):
    with pytest.raises(InvalidError, match=f"^{why}$"):
        pdf_text(file, 1, 10)


def test_what_was_read_before_the_process_ended_is_kept(child):
    child("""import os; os.write(1, b'{"count": 3}\\n{"page": 1, "text": "a"}\\n{"page": 2, "te'); os._exit(1)""")
    assert pdf_text(b"", 1, 10) == parent.PdfText(3, [PdfPage(1, "a")])


def test_a_page_the_process_ends_at_is_said_to_be_unread(child):
    child("""import os; os.write(1, b'{"count": 3}\\n'); os._exit(1)""")
    assert pdf_text(b"", 2, 10) == parent.PdfText(3, [PdfPage(2, None)])


def test_a_process_that_says_nothing_is_not_waited_for(child, monkeypatch):
    monkeypatch.setattr(parent, "MAX_SECONDS", -4.5)
    child("import time; time.sleep(60)")
    with pytest.raises(InvalidError, match=r"^It takes too long, or too much memory$"):
        pdf_text(b"", 1, 10)


@pytest.mark.parametrize(
    ("limit", "busy", "code"),
    [
        ("MAX_SECONDS = 0.3", "time.sleep(20)", pdf_child.ENDED),
        ("MAX_MEMORY = 200 * 1024 * 1024", "kept = b'x' * 300_000_000; time.sleep(20)", pdf_child.ENDED),
        # One long step, in which no other thread has its turn.
        ("MAX_SECONDS = 0.3", "re.match('(a+)+$', 'a' * 60 + 'b')", -signal.SIGXCPU),
    ],
)
def test_the_process_ends_itself_at_its_limits(limit, busy, code):
    program = f"""
import re, sys, time
from orylunex.attachments import pdf_child
def busy(*_):
    {busy}
pdf_child.{limit}
pdf_child.read = busy
sys.argv = ["", "1", "1"]
pdf_child.main()
"""
    done = subprocess.run([sys.executable, "-c", program], input=b"", timeout=9, check=False)
    assert done.returncode == code


def test_a_process_that_cannot_start_is_no_fault_of_the_file(child):
    child("import no_such_library")
    with pytest.raises(RuntimeError, match="does not work: it ended with 1"):
        pdf_text(pdf("a"), 1, 10)


@pytest.mark.parametrize("end", ["os._exit(3)", "os.kill(os.getpid(), 9)"])
def test_a_process_that_ended_at_a_limit_is_the_file_s_fault(child, end):
    child(f"import os; {end}")
    with pytest.raises(InvalidError, match="It takes too long"):
        pdf_text(pdf("a"), 1, 10)


def said(file, first=1, enough=10_000):
    lines = []
    pdf_child.read(file, first, enough, lines.append)
    return lines


def test_a_damaged_page_does_not_hide_the_others(monkeypatch):
    page = type(PdfReader(BytesIO(pdf("a"))).pages[0])
    real = page.extract_text

    def extract(self):
        text = real(self)
        if text == "Bad":
            raise ValueError
        return text * 9 if text == "Long" else text

    monkeypatch.setattr(page, "extract_text", extract)
    monkeypatch.setattr(pdf_child, "MAX_PAGE", 10)
    assert said(pdf("Bad", "Long", "Good")) == [
        {"count": 3},
        {"page": 1, "text": None},
        {"page": 2, "text": None},
        {"page": 3, "text": "Good"},
    ]


def test_it_begins_no_page_when_it_took_long_or_has_read_many(monkeypatch):
    file = pdf("a", "b", "c")
    monkeypatch.setattr(pdf_child, "MAX_PAGES", 2)
    assert [line["page"] for line in said(file)[1:]] == [1, 2]
    monkeypatch.setattr(pdf_child, "GOOD_SECONDS", -1)
    assert [line["page"] for line in said(file)[1:]] == [1]


def test_what_no_answer_may_hold_is_left_out_of_a_text():
    assert pdf_child.clean(" a\x00\x1b[1m\x9b\r\nb\rc\td\ud83d Việt 😀\n") == "a[1m\nb\nc\td Việt 😀"
