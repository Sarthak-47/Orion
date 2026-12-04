"""Phase 3b: documents, websites and searches, typing (all faked: nothing opens, nothing is typed)."""

import pytest

from orion.tools.documents import Documents, parse, safe_name
from orion.tools.typist import TypingRefused, Typist, keystrokes
from orion.tools.web import Web, to_url

CONTENT = """# Intro
- point one
- point two
A paragraph.
# Second
1. first
2. second"""


def test_parse_headings_bullets_and_paragraphs():
    sections = parse(CONTENT)
    assert [s.heading for s in sections] == ["Intro", "Second"]
    assert sections[0].items == [("bullet", "point one"), ("bullet", "point two"), ("para", "A paragraph.")]
    assert sections[1].items == [("bullet", "first"), ("bullet", "second")]


@pytest.mark.parametrize("kind, ext", [("pptx", "pptx"), ("PowerPoint", "pptx"), ("word", "docx"), ("pdf", "pdf")])
def test_documents_are_created_never_overwritten_and_opened(tmp_path, kind, ext):
    opened = []
    docs = Documents(folder=tmp_path, opener=opened.append)
    first = docs.create_document(kind, "Notes: v1", CONTENT)
    second = docs.create_document(kind, "Notes: v1", CONTENT)
    assert f"Notes v1.{ext}" in first and f"Notes v1 (2).{ext}" in second
    assert [p.name for p in opened] == [f"Notes v1.{ext}", f"Notes v1 (2).{ext}"]
    assert all(p.stat().st_size > 0 for p in opened)


def test_pptx_has_a_title_slide_and_one_slide_per_heading(tmp_path):
    from pptx import Presentation

    Documents(folder=tmp_path, opener=lambda p: None).create_document("pptx", "Black holes", CONTENT)
    titles = [s.shapes.title.text for s in Presentation(tmp_path / "Black holes.pptx").slides]
    assert titles == ["Black holes", "Intro", "Second"]


def test_unknown_kind_and_empty_content(tmp_path):
    docs = Documents(folder=tmp_path, opener=lambda p: None)
    assert "PowerPoint (pptx), Word (docx) or PDF" in docs.create_document("excel", "x", CONTENT)
    assert "needs content" in docs.create_document("pdf", "x", "  ")


def test_file_names_are_safe():
    assert safe_name('a/b\\c:d*e?f"g<h>i|j') == "abcdefghij"
    assert safe_name("...") == "Document"


# -- websites -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad",
    [
        "file:///C:/Windows",
        "javascript:alert(1)",
        "https://user:pw@evil.com",
        "ms-settings:privacy",
        "notes.txt",
        "C:/x",
    ],
)
def test_only_plain_web_addresses(bad):
    assert to_url(bad) is None


def test_site_names_and_searches():
    opened = []
    web = Web(opener=opened.append)
    assert "Opened www.youtube.com" in web.open_website("YouTube")
    web.search("GTA 6 trailer", "youtube")
    web.search("hum nawa mere", "spotify")
    assert opened == [
        "https://www.youtube.com",
        "https://www.youtube.com/results?search_query=GTA+6+trailer",
        "spotify:search:hum%20nawa%20mere",
    ]
    assert "can search" in web.search("x", "bing")


# -- typing ---------------------------------------------------------------------------


def test_keystrokes_never_press_plain_enter_and_skip_emoji():
    events = keystrokes("hi\nyo 😀")
    shift_down = (0x10, 0, 0)
    enter_down = (0x0D, 0, 0)
    i = events.index(enter_down)
    assert events[i - 1] == shift_down  # Enter only ever comes with Shift held
    assert all(scan < 0xD800 or scan > 0xDFFF for _, scan, _ in events)  # no emoji halves


def test_typing_is_refused_when_the_target_is_unsafe():
    def refuse(_app):
        raise TypingRefused("That's a terminal; ORION never types there.")

    sent = []
    t = Typist(send=lambda ev: sent.extend(ev) or len(ev), check=refuse)
    out = t.type_text("rm -rf /")
    assert out.startswith("Didn't type anything") and sent == []


def test_typing_into_a_safe_target():
    sent = []
    t = Typist(send=lambda ev: sent.extend(ev) or len(ev), check=lambda _app: "notepad")
    assert t.type_text("hello") == "Typed 5 characters into notepad."
    assert len(sent) == 10  # down + up per character
    assert "Nothing to type" in t.type_text("")
    assert "over" in t.type_text("x" * 5000)


def test_terminals_are_recognised():
    from orion.tools.typist import TERMINALS

    assert {"cmd", "powershell", "windowsterminal", "pwsh"} <= TERMINALS
