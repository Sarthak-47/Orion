"""Creating documents (Tier 1): PowerPoint, Word and PDF, saved as new files in the project's output\\ folder.

The brain writes the content in a simple form, and ORION lays it out:
    # Heading        a new slide (PowerPoint) or a heading (Word, PDF)
    - point          a bullet point
    anything else    a paragraph
Files are never overwritten: "Black holes.pptx" becomes "Black holes (2).pptx" if it already exists.
"""

from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from orion.paths import OUTPUT
from orion.safety.paths import check_write
from orion.safety.tiers import Level

MAX_CHARS = 20_000
KINDS = {"pptx": "pptx", "powerpoint": "pptx", "ppt": "pptx", "slides": "pptx", "presentation": "pptx",
         "docx": "docx", "word": "docx", "doc": "docx",
         "pdf": "pdf"}  # fmt: skip


@dataclass
class Section:
    heading: str
    items: list[tuple[str, str]] = field(default_factory=list)  # ("bullet" | "para", text)


def parse(content: str) -> list[Section]:
    sections: list[Section] = []
    current = Section("")
    for raw in content.replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            if current.heading or current.items:
                sections.append(current)
            current = Section(line.lstrip("#").strip())
        elif re.match(r"^([-*•]|\d+[.)])\s+", line):
            current.items.append(("bullet", re.sub(r"^([-*•]|\d+[.)])\s+", "", line)))
        else:
            current.items.append(("para", line))
    if current.heading or current.items:
        sections.append(current)
    return sections


def safe_name(title: str) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", title).strip(" .")[:80]
    return name or "Document"


def unique_path(folder: Path, name: str, ext: str) -> Path:
    path = folder / f"{name}.{ext}"
    n = 2
    while path.exists():
        path = folder / f"{name} ({n}).{ext}"
        n += 1
    return path


# -- writers -------------------------------------------------------------------------------


def write_pptx(path: Path, title: str, sections: list[Section]) -> None:
    from pptx import Presentation
    from pptx.util import Pt

    prs = Presentation()
    first = prs.slides.add_slide(prs.slide_layouts[0])  # title slide
    first.shapes.title.text = title
    if len(first.placeholders) > 1:
        first.placeholders[1].text = "Made by ORION"
    for section in sections:
        slide = prs.slides.add_slide(prs.slide_layouts[1])  # title and content
        slide.shapes.title.text = section.heading or title
        body = slide.placeholders[1].text_frame
        body.clear()
        for i, (kind, text) in enumerate(section.items or [("para", "")]):
            para = body.paragraphs[0] if i == 0 else body.add_paragraph()
            para.text = text
            para.level = 0
            if kind == "para":
                para.font.size = Pt(18)
    prs.save(path)


def write_docx(path: Path, title: str, sections: list[Section]) -> None:
    from docx import Document

    doc = Document()
    doc.add_heading(title, level=0)
    for section in sections:
        if section.heading:
            doc.add_heading(section.heading, level=1)
        for kind, text in section.items:
            doc.add_paragraph(text, style="List Bullet" if kind == "bullet" else None)
    doc.save(path)


def _pdf_font(pdf) -> str:
    """A Windows font that has ₹ and other symbols; the PDF's built-in fonts only cover Latin-1."""
    fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    regular, bold = fonts / "arial.ttf", fonts / "arialbd.ttf"
    if regular.exists():
        pdf.add_font("ORION", "", str(regular))
        pdf.add_font("ORION", "B", str(bold if bold.exists() else regular))
        symbols = fonts / "seguisym.ttf"  # ✓, arrows and other symbols Arial lacks
        if symbols.exists():
            pdf.add_font("ORIONSYM", "", str(symbols))
            pdf.set_fallback_fonts(["ORIONSYM"], exact_match=False)
        return "ORION"
    return "helvetica"


def write_pdf(path: Path, title: str, sections: list[Section]) -> None:
    from fpdf import FPDF

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    family = _pdf_font(pdf)
    text = (lambda s: s) if family == "ORION" else (lambda s: s.encode("latin-1", "replace").decode("latin-1"))
    pdf.set_font(family, "B", 20)
    pdf.multi_cell(0, 10, text(title))
    pdf.ln(4)
    for section in sections:
        if section.heading:
            pdf.set_font(family, "B", 15)
            pdf.multi_cell(0, 8, text(section.heading))
            pdf.ln(1)
        pdf.set_font(family, "", 12)
        for kind, line in section.items:
            pdf.multi_cell(0, 6, text(("•  " if kind == "bullet" else "") + line))
            pdf.ln(1)
        pdf.ln(3)
    pdf.output(str(path))


WRITERS = {"pptx": write_pptx, "docx": write_docx, "pdf": write_pdf}


class Documents:
    def __init__(self, folder: Path = OUTPUT, opener=None) -> None:
        self.folder = folder
        self._open = opener if opener is not None else _open_file

    def create_document(self, kind: str, title: str, content: str) -> str:
        """Create a PowerPoint (pptx), Word (docx) or PDF file. Content: '# Heading' starts a slide or
        section, '- point' is a bullet, other lines are paragraphs. Saved as a new file and opened."""
        ext = KINDS.get(kind.strip().lower().lstrip("."))
        if ext is None:
            return "ORION can make a PowerPoint (pptx), Word (docx) or PDF. Ask which one."
        if not content.strip():
            return "The document needs content. Write it first, then call this again."
        if len(content) > MAX_CHARS:
            return f"That's over {MAX_CHARS} characters; make it shorter."
        sections = parse(content)
        self.folder.mkdir(parents=True, exist_ok=True)
        path = unique_path(self.folder, safe_name(title), ext)
        allowed = check_write(path, [self.folder])
        if allowed.level != Level.SAFE:  # the output folder itself was pointed somewhere it mustn't be
            return allowed.reason
        WRITERS[ext](path, title.strip() or "Document", sections)
        self._open(path)
        n = len(sections)
        unit = "slides" if ext == "pptx" else "sections"
        return f"Created {path.name} ({n} {unit}) in ORION's output folder and opened it."


def _open_file(path: Path) -> None:
    if sys.platform == "win32":
        os.startfile(path)  # noqa: S606 (a file ORION itself just created in its output folder)
