# # # artifact/generators/pdf_gen.py

# # from __future__ import annotations

# # import re
# # from dataclasses import dataclass
# # from typing import List, Optional, Dict, Any

# # from reportlab.lib.pagesizes import A4
# # from reportlab.lib.units import inch
# # from reportlab.lib.enums import TA_CENTER, TA_LEFT
# # from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
# # from reportlab.platypus import (
# #     SimpleDocTemplate,
# #     Paragraph,
# #     Spacer,
# #     ListFlowable,
# #     ListItem,
# #     PageBreak,
# # )

# # # ---------- Helpers: wrapping & cleanup ----------

# # # Add zero-width break opportunities after safe URL punctuation
# # _ZWSP = "\u200b"
# # _URL_BREAK_RE = re.compile(r"([/\-_.?&=#:%])")

# # def insert_soft_breaks(text: str) -> str:
# #     """
# #     Inserts zero-width spaces after characters where it's safe to wrap.
# #     This fixes long URLs being cut off at page edge.
# #     """
# #     if not text:
# #         return ""
# #     # Only do this if it looks like it contains a URL or long token
# #     if "http://" in text or "https://" in text or len(text) > 80:
# #         text = _URL_BREAK_RE.sub(r"\1" + _ZWSP, text)
# #     return text


# # def normalize_whitespace(s: str) -> str:
# #     s = (s or "").replace("\r\n", "\n").replace("\r", "\n")
# #     # collapse excessive spaces (but keep newlines)
# #     s = re.sub(r"[ \t]+", " ", s)
# #     return s.strip()


# # # ---------- Minimal “spec” (works even if you only have raw text) ----------

# # @dataclass
# # class PdfBlock:
# #     kind: str  # title | heading | paragraph | bullets | pagebreak
# #     text: Optional[str] = None
# #     items: Optional[List[str]] = None
# #     level: int = 1


# # _HEADING_RE = re.compile(r"^(\d+(\.\d+)*)\s*[\)\.]?\s+(.+)$")  # "1. X", "2) Y", "1.1 Z"

# # def text_to_blocks(raw: str) -> List[PdfBlock]:
# #     """
# #     Converts raw LLM text into structured blocks.
# #     Fixes the "headings became bullets" issue.
# #     """
# #     raw = normalize_whitespace(raw)
# #     if not raw:
# #         return []

# #     lines = [ln.strip() for ln in raw.split("\n") if ln.strip()]
# #     blocks: List[PdfBlock] = []

# #     # Title heuristic: first line if it’s short and not "Table of Contents"
# #     if lines and len(lines[0]) <= 120 and "table of contents" not in lines[0].lower():
# #         blocks.append(PdfBlock(kind="title", text=lines[0]))
# #         lines = lines[1:]

# #     current_bullets: List[str] = []

# #     def flush_bullets():
# #         nonlocal current_bullets
# #         if current_bullets:
# #             # remove empty bullet artifacts
# #             clean = [b for b in (x.strip() for x in current_bullets) if b and b != "•"]
# #             if clean:
# #                 blocks.append(PdfBlock(kind="bullets", items=clean))
# #             current_bullets = []

# #     for ln in lines:
# #         # normalize common bullet markers
# #         is_bullet = ln.startswith(("•", "-", "*"))
# #         bullet_text = ln.lstrip("•-*").strip() if is_bullet else ln

# #         # Fix: headings sometimes come as "• 1. Geography..."
# #         # If it matches a heading pattern, treat as heading not bullet
# #         m = _HEADING_RE.match(bullet_text)
# #         if m:
# #             flush_bullets()
# #             blocks.append(PdfBlock(kind="heading", text=f"{m.group(1)}. {m.group(3).strip()}", level=1))
# #             continue

# #         # "Table of Contents" should be heading
# #         if bullet_text.lower() in ("table of contents", "contents"):
# #             flush_bullets()
# #             blocks.append(PdfBlock(kind="heading", text="Table of Contents", level=1))
# #             continue

# #         # If bullet line, accumulate
# #         if is_bullet:
# #             current_bullets.append(bullet_text)
# #             continue

# #         # Normal paragraph
# #         flush_bullets()
# #         blocks.append(PdfBlock(kind="paragraph", text=bullet_text))

# #     flush_bullets()
# #     return blocks


# # # ---------- Main render function ----------

# # def generate_pdf_from_text(
# #     output_path: str,
# #     llm_text: str,
# #     page_size=A4,
# #     title: Optional[str] = None,
# # ) -> None:
# #     """
# #     Generates a well-wrapped PDF from raw LLM text using ReportLab Platypus.
# #     This prevents cut-off text and fixes heading/bullet formatting.
# #     """
# #     styles = getSampleStyleSheet()

# #     # Title style
# #     title_style = ParagraphStyle(
# #         "TitleStyle",
# #         parent=styles["Title"],
# #         alignment=TA_CENTER,
# #         spaceAfter=18,
# #     )

# #     # Headings
# #     h1 = ParagraphStyle(
# #         "H1",
# #         parent=styles["Heading2"],
# #         alignment=TA_LEFT,
# #         spaceBefore=12,
# #         spaceAfter=8,
# #         keepWithNext=True,
# #     )

# #     # Body: enable wordWrap='CJK' to break very long tokens if needed
# #     body = ParagraphStyle(
# #         "Body",
# #         parent=styles["BodyText"],
# #         fontSize=11,
# #         leading=14,
# #         spaceAfter=8,
# #         wordWrap="CJK",
# #     )

# #     bullet_style = ParagraphStyle(
# #         "BulletText",
# #         parent=body,
# #         leftIndent=18,
# #         spaceAfter=4,
# #         wordWrap="CJK",
# #     )

# #     doc = SimpleDocTemplate(
# #         output_path,
# #         pagesize=page_size,
# #         leftMargin=0.9 * inch,
# #         rightMargin=0.9 * inch,
# #         topMargin=0.85 * inch,
# #         bottomMargin=0.85 * inch,
# #         title=title or "",
# #     )

# #     story: List[Any] = []

# #     blocks = text_to_blocks(llm_text)

# #     # If caller provided explicit title, place it first
# #     if title:
# #         story.append(Paragraph(insert_soft_breaks(title), title_style))
# #         story.append(Spacer(1, 8))

# #     for blk in blocks:
# #         if blk.kind == "title" and blk.text:
# #             story.append(Paragraph(insert_soft_breaks(blk.text), title_style))
# #             continue

# #         if blk.kind == "heading" and blk.text:
# #             story.append(Paragraph(insert_soft_breaks(blk.text), h1))
# #             continue

# #         if blk.kind == "paragraph" and blk.text:
# #             story.append(Paragraph(insert_soft_breaks(blk.text), body))
# #             continue

# #         if blk.kind == "bullets" and blk.items:
# #             items = [
# #                 ListItem(Paragraph(insert_soft_breaks(it), bullet_style))
# #                 for it in blk.items
# #             ]
# #             story.append(
# #                 ListFlowable(
# #                     items,
# #                     bulletType="bullet",
# #                     start="•",
# #                     leftIndent=18,
# #                     bulletFontSize=11,
# #                 )
# #             )
# #             story.append(Spacer(1, 6))
# #             continue

# #         if blk.kind == "pagebreak":
# #             story.append(PageBreak())

# #     doc.build(story)




# ##############################################

# from __future__ import annotations

# import io
# import re
# from typing import Iterable, List

# from reportlab.lib.pagesizes import LETTER
# from reportlab.lib.units import inch
# from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
# from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, ListFlowable, ListItem
# from reportlab.lib.enums import TA_CENTER, TA_LEFT


# def _insert_soft_breaks_for_urls(text: str) -> str:
#     """
#     Helps ReportLab wrap very long URLs/paths by inserting zero-width spaces
#     after common URL separators.
#     """
#     zwsp = "\u200b"
#     # Add ZWSP after separators so long tokens can break
#     return re.sub(r"([/\-_=?&%#.:])", r"\1" + zwsp, text)


# def _is_bullet_line(line: str) -> bool:
#     s = line.strip()
#     return s.startswith(("-", "*", "•"))


# def _strip_bullet(line: str) -> str:
#     s = line.strip()
#     if s.startswith(("•", "-", "*")):
#         return s[1:].strip()
#     return s


# def generate_pdf_from_text(
#     *,
#     title: str,
#     body_text: str,
#     page_size=LETTER,
#     left_margin_in: float = 1.0,
#     right_margin_in: float = 1.0,
#     top_margin_in: float = 1.0,
#     bottom_margin_in: float = 1.0,
# ) -> bytes:
#     """
#     Generates a wrapped, well-aligned PDF from plain text that may contain:
#     - headings as normal lines
#     - paragraphs separated by blank lines
#     - bullet lines starting with -, *, or •
#     """
#     buf = io.BytesIO()

#     doc = SimpleDocTemplate(
#         buf,
#         pagesize=page_size,
#         leftMargin=left_margin_in * inch,
#         rightMargin=right_margin_in * inch,
#         topMargin=top_margin_in * inch,
#         bottomMargin=bottom_margin_in * inch,
#         title=title,
#     )

#     styles = getSampleStyleSheet()

#     title_style = ParagraphStyle(
#         "TitleCustom",
#         parent=styles["Title"],
#         alignment=TA_CENTER,
#         spaceAfter=12,
#     )

#     body_style = ParagraphStyle(
#         "BodyCustom",
#         parent=styles["BodyText"],
#         alignment=TA_LEFT,
#         leading=14,
#         spaceAfter=8,
#         wordWrap="CJK",  # important: allows breaking long “words”
#     )

#     bullet_style = ParagraphStyle(
#         "BulletCustom",
#         parent=body_style,
#         leftIndent=0,
#         spaceAfter=4,
#     )

#     story: List = []
#     story.append(Paragraph(_insert_soft_breaks_for_urls(title), title_style))
#     story.append(Spacer(1, 0.2 * inch))

#     # Build content blocks:
#     # - collect consecutive bullet lines as one ListFlowable
#     # - treat other text as paragraphs
#     lines = body_text.splitlines()
#     i = 0
#     while i < len(lines):
#         line = lines[i].rstrip()

#         # Blank line => spacing
#         if not line.strip():
#             story.append(Spacer(1, 0.12 * inch))
#             i += 1
#             continue

#         # Bullet block
#         if _is_bullet_line(line):
#             bullets: List[ListItem] = []
#             while i < len(lines) and _is_bullet_line(lines[i]):
#                 raw = _strip_bullet(lines[i])
#                 raw = _insert_soft_breaks_for_urls(raw)
#                 bullets.append(ListItem(Paragraph(raw, bullet_style)))
#                 i += 1

#             story.append(
#                 ListFlowable(
#                     bullets,
#                     bulletType="bullet",
#                     leftIndent=14,
#                     bulletFontName="Helvetica",
#                     bulletFontSize=10,
#                     bulletOffsetY=2,
#                 )
#             )
#             story.append(Spacer(1, 0.08 * inch))
#             continue

#         # Paragraph block: keep consuming lines until blank line
#         para_lines: List[str] = []
#         while i < len(lines) and lines[i].strip() and not _is_bullet_line(lines[i]):
#             para_lines.append(lines[i].strip())
#             i += 1

#         para_text = " ".join(para_lines)
#         para_text = _insert_soft_breaks_for_urls(para_text)
#         story.append(Paragraph(para_text, body_style))

#     doc.build(story)
#     return buf.getvalue()


#########
# artifact/generators/pdf_gen.py
from __future__ import annotations

import re
import io
from typing import List

from reportlab.lib.pagesizes import LETTER
from reportlab.lib.units import inch
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, ListFlowable, ListItem
from reportlab.lib.enums import TA_CENTER, TA_LEFT

from ..schemas import PdfSpec


def _insert_soft_breaks_for_urls(text: str) -> str:
    zwsp = "\u200b"
    return re.sub(r"([/\-_=?&%#.:])", r"\1" + zwsp, text)


def _is_bullet_line(line: str) -> bool:
    s = line.strip()
    return s.startswith(("-", "*", "•"))


def _strip_bullet(line: str) -> str:
    s = line.strip()
    if s.startswith(("•", "-", "*")):
        return s[1:].strip()
    return s


def generate_pdf_from_text(
    *,
    title: str,
    body_text: str,
    page_size=LETTER,
    left_margin_in: float = 1.0,
    right_margin_in: float = 1.0,
    top_margin_in: float = 1.0,
    bottom_margin_in: float = 1.0,
) -> bytes:
    buf = io.BytesIO()

    doc = SimpleDocTemplate(
        buf,
        pagesize=page_size,
        leftMargin=left_margin_in * inch,
        rightMargin=right_margin_in * inch,
        topMargin=top_margin_in * inch,
        bottomMargin=bottom_margin_in * inch,
        title=title,
    )

    styles = getSampleStyleSheet()

    title_style = ParagraphStyle(
        "TitleCustom",
        parent=styles["Title"],
        alignment=TA_CENTER,
        spaceAfter=12,
    )

    body_style = ParagraphStyle(
        "BodyCustom",
        parent=styles["BodyText"],
        alignment=TA_LEFT,
        leading=14,
        spaceAfter=8,
        wordWrap="CJK",
    )

    bullet_style = ParagraphStyle(
        "BulletCustom",
        parent=body_style,
        leftIndent=0,
        spaceAfter=4,
    )

    story: List = []
    story.append(Paragraph(_insert_soft_breaks_for_urls(title), title_style))
    story.append(Spacer(1, 0.2 * inch))

    lines = body_text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i].rstrip()

        if not line.strip():
            story.append(Spacer(1, 0.12 * inch))
            i += 1
            continue

        if _is_bullet_line(line):
            bullets: List[ListItem] = []
            while i < len(lines) and _is_bullet_line(lines[i]):
                raw = _strip_bullet(lines[i])
                raw = _insert_soft_breaks_for_urls(raw)
                bullets.append(ListItem(Paragraph(raw, bullet_style)))
                i += 1

            story.append(
                ListFlowable(
                    bullets,
                    bulletType="bullet",
                    leftIndent=14,
                    bulletFontName="Helvetica",
                    bulletFontSize=10,
                    bulletOffsetY=2,
                )
            )
            story.append(Spacer(1, 0.08 * inch))
            continue

        para_lines: List[str] = []
        while i < len(lines) and lines[i].strip() and not _is_bullet_line(lines[i]):
            para_lines.append(lines[i].strip())
            i += 1

        para_text = _insert_soft_breaks_for_urls(" ".join(para_lines))
        story.append(Paragraph(para_text, body_style))

    doc.build(story)
    return buf.getvalue()


# ✅ Compatibility exports (so service.py can import either name)
def generate_pdf(spec: PdfSpec) -> bytes:
    body = "\n".join([f"- {b}" for b in spec.bullets])
    return generate_pdf_from_text(title=spec.title, body_text=body)


def generate_pdf_bytes(spec: PdfSpec) -> bytes:
    return generate_pdf(spec)
