from __future__ import annotations

import json
import re
from typing import Any, Dict, Optional, Type, TypeVar

from google import genai
from google.genai import types

from .schemas import (
    ArtifactType, PdfSpec, DocxSpec, XlsxSpec, PptxSpec, PngChartSpec, PngSpec
)

T = TypeVar("T")

_JSON_RE = re.compile(r"\{.*\}", re.DOTALL)


class SpecBuilder:
    """
    Uses Gemini (MODEL_DECIDER) to produce STRICT JSON specs.
    If parsing fails, falls back to minimal safe specs.
    """

    def __init__(self, client_provider, model_decider: str, logger, session_only: bool = False):
        self._client_provider = client_provider  # function returning genai.Client
        self._model_decider = model_decider
        self._log = logger
        self._session_only = session_only

    async def _gemini_json(self, system_instruction: str, user_prompt: str) -> Dict[str, Any]:
        client: genai.Client = self._client_provider()

        cfg = types.GenerateContentConfig(
            system_instruction=system_instruction,
            response_mime_type="application/json",
        )
        resp = await client.aio.models.generate_content(
            model=self._model_decider,
            contents=user_prompt,
            config=cfg,
        )

        txt = resp.candidates[0].content.parts[0].text.strip()
        # Sometimes model wraps JSON in text; extract best-effort.
        m = _JSON_RE.search(txt)
        raw = m.group(0) if m else txt
        return json.loads(raw)

    async def build(self, atype: ArtifactType, prompt: str, title_hint: Optional[str] = None):
        if self._session_only:
            return self._build_from_prompt(atype, prompt, title_hint)
        if atype == ArtifactType.pdf:
            return await self._build_pdf(prompt, title_hint)
        if atype == ArtifactType.docx:
            return await self._build_docx(prompt, title_hint)
        if atype == ArtifactType.xlsx:
            return await self._build_xlsx(prompt, title_hint)
        if atype == ArtifactType.pptx:
            return await self._build_pptx(prompt, title_hint)
        if atype == ArtifactType.png:
            return await self._build_png(prompt, title_hint)
        if atype == ArtifactType.png_chart:
            return await self._build_png_chart(prompt, title_hint)
        raise ValueError(f"Unsupported artifact type: {atype}")

    def _normalize_lines(self, prompt: str) -> list[str]:
        text = (prompt or "").strip()
        if not text:
            return ["(empty)"]
        lines = []
        for raw in text.splitlines():
            line = raw.strip().lstrip("-•*").strip()
            if line:
                lines.append(line)
        if len(lines) == 1 and len(lines[0]) > 200:
            # Split long single-line content into sentences for readability.
            parts = re.split(r"(?<=[.!?])\s+", lines[0])
            lines = [p.strip() for p in parts if p.strip()] or lines
        return lines or [text]

    def _title_from(self, prompt: str, title_hint: Optional[str]) -> str:
        if title_hint:
            return title_hint
        lines = self._normalize_lines(prompt)
        return (lines[0][:80] if lines else "Document") or "Document"

    def _build_from_prompt(self, atype: ArtifactType, prompt: str, title_hint: Optional[str]):
        lines = self._normalize_lines(prompt)
        title = self._title_from(prompt, title_hint)
        if atype == ArtifactType.pdf:
            return PdfSpec(title=title, bullets=lines)
        if atype == ArtifactType.docx:
            return DocxSpec(title=title, sections=[{"heading": "Content", "bullets": lines}])
        if atype == ArtifactType.xlsx:
            return XlsxSpec(columns=["Content"], rows=[[ln] for ln in lines])
        if atype == ArtifactType.pptx:
            return PptxSpec(title=title, slides=[{"title": title, "bullets": lines}])
        if atype == ArtifactType.png:
            return PngSpec(title=title, subtitle="", sections=[{"heading": "Content", "bullets": lines}], footer="")
        if atype == ArtifactType.png_chart:
            x_vals = [f"Item {i+1}" for i in range(len(lines) or 1)]
            y_vals = [1.0 for _ in range(len(x_vals))]
            return PngChartSpec(title=title, x=x_vals, y=y_vals, chart_type="bar")
        raise ValueError(f"Unsupported artifact type: {atype}")

    async def _build_pdf(self, prompt: str, title_hint: Optional[str]):
        sys = """
Return ONLY valid JSON matching:
{
  "title": "string",
  "bullets": ["string", ...]
}
No markdown. No extra keys.
The bullets must be the actual PDF content (facts/sections), NOT instructions about how to create/save/export a PDF.
""".strip()
        try:
            data = await self._gemini_json(sys, prompt)
            if title_hint and not data.get("title"):
                data["title"] = title_hint
            if not data.get("bullets"):
                data["bullets"] = [prompt]
            if not data.get("title"):
                data["title"] = title_hint or "Document"
            return PdfSpec.model_validate(data)
        except Exception as e:
            self._log.warning("PDF spec fallback. err=%s", e)
            return PdfSpec(title=title_hint or "Document", bullets=[prompt])

    async def _build_docx(self, prompt: str, title_hint: Optional[str]):
        sys = """
Return ONLY valid JSON matching:
{
  "title": "string",
  "sections": [
    {"heading": "string", "bullets": ["string", ...]}
  ]
}
No markdown. No extra keys.
The sections/bullets must be the actual document content (headings + key points), NOT instructions about how to create/save/export a DOCX.
""".strip()
        try:
            data = await self._gemini_json(sys, prompt)
            if title_hint and not data.get("title"):
                data["title"] = title_hint
            if not data.get("title"):
                data["title"] = title_hint or "Document"
            if not data.get("sections"):
                data["sections"] = [{"heading": "Content", "bullets": [prompt]}]
            return DocxSpec.model_validate(data)
        except Exception as e:
            self._log.warning("DOCX spec fallback. err=%s", e)
            return DocxSpec(title=title_hint or "Document", sections=[{"heading": "Content", "bullets": [prompt]}])

    async def _build_xlsx(self, prompt: str, title_hint: Optional[str]):
        sys = """
Return ONLY valid JSON matching:
{
  "sheet_name": "Sheet1",
  "columns": ["col1","col2",...],
  "rows": [[...], [...]]
}
No markdown. No extra keys.
The rows must contain the actual table/spreadsheet data requested, NOT instructions about how to create/save/export an Excel file.
""".strip()
        try:
            data = await self._gemini_json(sys, prompt)
            if not data.get("columns"):
                data["columns"] = ["Content"]
            if not data.get("rows"):
                data["rows"] = [[prompt]]
            return XlsxSpec.model_validate(data)
        except Exception as e:
            self._log.warning("XLSX spec fallback. err=%s", e)
            return XlsxSpec(columns=["Prompt"], rows=[[prompt]])

    async def _build_pptx(self, prompt: str, title_hint: Optional[str]):
        sys = """
Return ONLY valid JSON matching:
{
  "title": "string",
  "slides": [
    {"title":"string","bullets":["string",...]}
  ]
}
No markdown. No extra keys.
The slides/bullets must be the actual presentation content, NOT instructions about how to create/save/export a PPTX.
""".strip()
        try:
            data = await self._gemini_json(sys, prompt)
            if title_hint and not data.get("title"):
                data["title"] = title_hint
            if not data.get("title"):
                data["title"] = title_hint or "Deck"
            if not data.get("slides"):
                data["slides"] = [{"title": "Overview", "bullets": [prompt]}]
            return PptxSpec.model_validate(data)
        except Exception as e:
            self._log.warning("PPTX spec fallback. err=%s", e)
            return PptxSpec(title=title_hint or "Deck", slides=[{"title": "Summary", "bullets": [prompt]}])

    async def _build_png_chart(self, prompt: str, title_hint: Optional[str]):
        sys = """
Return ONLY valid JSON matching:
{
  "title": "string",
  "x": ["Jan","Feb",...],
  "y": [10,12,...],
  "chart_type": "line",
  "x_label": "",
  "y_label": ""
}
No markdown. No extra keys.
This JSON is used to render a chart image. Do NOT include instructions about how to create/save/export an image.
""".strip()
        try:
            data = await self._gemini_json(sys, prompt)
            if title_hint and not data.get("title"):
                data["title"] = title_hint
            return PngChartSpec.model_validate(data)
        except Exception as e:
            self._log.warning("PNG chart spec fallback. err=%s", e)
            return PngChartSpec(title=title_hint or "Chart", x=["Value"], y=[1.0], chart_type="bar")

    async def _build_png(self, prompt: str, title_hint: Optional[str]):
        sys = """
Return ONLY valid JSON matching:
{
  "title": "string",
  "subtitle": "string",
  "sections": [
    {"heading": "string", "bullets": ["string", ...]}
  ],
  "footer": "string"
}
No markdown. No extra keys.
The sections/bullets must be the actual content to appear in the PNG, NOT instructions about how to create/save/export a PNG.
""".strip()
        try:
            data = await self._gemini_json(sys, prompt)
            if title_hint and not data.get("title"):
                data["title"] = title_hint
            return PngSpec.model_validate(data)
        except Exception as e:
            self._log.warning("PNG spec fallback. err=%s", e)
            return PngSpec(
                title=title_hint or "PNG Document",
                subtitle="",
                sections=[{"heading": "Content", "bullets": [prompt]}],
                footer="",
            )
