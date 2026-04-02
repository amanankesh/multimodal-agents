from __future__ import annotations

import io
from pptx import Presentation

from ..schemas import PptxSpec


def generate_pptx(spec: PptxSpec) -> bytes:
    prs = Presentation()

    # Title slide
    slide = prs.slides.add_slide(prs.slide_layouts[0])
    slide.shapes.title.text = spec.title[:120]

    # Content slides
    for s in spec.slides[:20]:
        slide = prs.slides.add_slide(prs.slide_layouts[1])
        slide.shapes.title.text = s.title[:120]
        tf = slide.shapes.placeholders[1].text_frame
        tf.clear()
        for i, b in enumerate(s.bullets[:12]):
            p = tf.add_paragraph() if i > 0 else tf.paragraphs[0]
            p.text = str(b)[:200]

    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()
