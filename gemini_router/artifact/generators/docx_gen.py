from __future__ import annotations

import io
from docx import Document

from ..schemas import DocxSpec


def generate_docx(spec: DocxSpec) -> bytes:
    doc = Document()
    doc.add_heading(spec.title, level=1)

    for sec in spec.sections[:50]:
        heading = (sec.get("heading") or "Section").strip()
        bullets = sec.get("bullets") or []
        doc.add_heading(heading, level=2)
        for b in bullets[:50]:
            doc.add_paragraph(str(b), style="List Bullet")

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
