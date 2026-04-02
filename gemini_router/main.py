"""
main.py — Gemini Router (OpenAI-compatible) + optional Artifact endpoints

Key fixes vs your broken versions:
1) `app` is defined FIRST (so no more "NameError: app is not defined")
2) We DO NOT call `build_store()` from main (so no more "build_store not defined")
3) Artifact routes are mounted ONLY AFTER `app` exists, and only if ARTIFACTS_ENABLED=true
4) We DO NOT re-define /v1/artifacts/* in main.py (artifact/routes.py owns those endpoints)
"""
from __future__ import annotations
import os
from dotenv import load_dotenv
load_dotenv() 

import os
import json
import re
import io
import time
import uuid
import hashlib
import logging
import asyncio
import threading
import base64
from typing import Any, Dict, List, Optional, Tuple, AsyncIterator

from fastapi import FastAPI, Request, Body, HTTPException
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
from PIL import Image

from google import genai
from google.genai import types
from google.genai.errors import ClientError, ServerError, APIError
import google.auth
from google.auth.transport.requests import Request as GoogleAuthRequest
import requests

from artifact.schemas import ArtifactGenerateRequest, ArtifactMetadata, ArtifactType



# ============================================================
# Logging
# ============================================================

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
logging.basicConfig(
    level=LOG_LEVEL,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("gemini_router")

# ============================================================
# App (IMPORTANT: define app before calling init_artifact_routes)
# ============================================================

app = FastAPI(title="Gemini Router (OpenAI-compatible)")

# ============================================================
# Config / Constants
# ============================================================


MODEL_DECIDER = os.getenv("MODEL_DECIDER", "gemini-3-flash-preview")
OWUI_MODEL_ID = os.getenv("OWUI_MODEL_ID", "gemini-router")
OWUI_MODEL_DISPLAY = os.getenv("OWUI_MODEL_DISPLAY", "Gemini Router")

USE_VERTEX_AI = os.getenv("USE_VERTEX_AI", "true").lower() == "true"
GOOGLE_CLOUD_PROJECT = os.getenv("GOOGLE_CLOUD_PROJECT", "")
GOOGLE_CLOUD_LOCATION = os.getenv("GOOGLE_CLOUD_LOCATION", "global")

ARTIFACTS_ENABLED = os.getenv("ARTIFACTS_ENABLED", "true").lower() == "true"
# Auto-artifact is now intent-based only (no topic auto-generation).
ARTIFACTS_AUTO_ENABLED = os.getenv("ARTIFACTS_AUTO_ENABLED", "true").lower() == "true"
ARTIFACTS_AUTO_TYPE = os.getenv("ARTIFACTS_AUTO_TYPE", "docx").strip().lower()
ARTIFACTS_SESSION_ONLY = os.getenv("ARTIFACTS_SESSION_ONLY", "true").lower() == "true"

IMAGEN_MODEL_ID = os.getenv("IMAGEN_MODEL_ID", "imagen-4.0-generate-001")
IMAGEN_PROJECT = os.getenv("IMAGEN_PROJECT", GOOGLE_CLOUD_PROJECT) or GOOGLE_CLOUD_PROJECT
IMAGEN_LOCATION = os.getenv("IMAGEN_LOCATION", "us-central1")
IMAGEN_MODEL = os.getenv("IMAGEN_MODEL", IMAGEN_MODEL_ID)
IMAGE_MODELS_ENABLED = os.getenv("IMAGE_MODELS_ENABLED", "true").lower() == "true"
OWUI_EXPOSE_IMAGE_MODELS = os.getenv("OWUI_EXPOSE_IMAGE_MODELS", "true").lower() == "true"

IMAGE_IMAGE_MODELS: List[str] = []
if IMAGE_MODELS_ENABLED and IMAGEN_MODEL_ID:
    IMAGE_IMAGE_MODELS.append(IMAGEN_MODEL_ID)

_EXTRA_OPENAI_BASE_URLS = [
    u.strip() for u in os.getenv("OPENAI_COMPATIBLE_BASE_URLS", "").split(",") if u.strip()
]
OPENAI_COMPATIBLE_BASE_URLS = []
OPENAI_COMPATIBLE_BASE_URLS.append("https://gemini-agent.project-dev.jiostar.com")
OPENAI_COMPATIBLE_BASE_URLS.extend(_EXTRA_OPENAI_BASE_URLS)
OPENAI_COMPATIBLE_BASE_URLS = [u.rstrip("/") for u in dict.fromkeys(OPENAI_COMPATIBLE_BASE_URLS)]

INTERNAL_MODELS: List[Dict[str, Any]] = [
    {"id": "gemini-3-flash-preview", "name": "gemini-3-flash-preview", "image_generation": False},
    {"id": "gemini-3-pro-preview", "name": "gemini-3-pro-preview", "image_generation": False},
    {"id": "gemini-revenue-pipe", "name": "Gemini - Revenue Agent", "image_generation": False},
    {"id": "gemini-viewership-pipe", "name": "Gemini - Viewership Agent", "image_generation": False},
]
if IMAGE_MODELS_ENABLED:
    # Imagen only
    INTERNAL_MODELS.append({"id": IMAGEN_MODEL_ID, "name": IMAGEN_MODEL_ID, "image_generation": True})

INTERNAL_MODEL_IDS = {m["id"] for m in INTERNAL_MODELS}


class Valves(BaseModel):
    USE_VERTEX_AI: bool = Field(
        default=os.getenv("USE_VERTEX_AI", "true").lower() == "true",
        description="Use Vertex AI via ADC (Workload Identity/service account).",
    )

    VERTEX_PROJECT: Optional[str] = Field(
        default=os.getenv("GOOGLE_CLOUD_PROJECT") or "js-project-dslabs",
        description="Vertex Project ID",
    )

    VERTEX_LOCATION: str = Field(
        default=os.getenv("GOOGLE_CLOUD_LOCATION") or "global",
        description="Vertex Location",
    )

    IMAGEN_PROJECT: str = Field(
        default=os.getenv("IMAGEN_PROJECT") or os.getenv("GOOGLE_CLOUD_PROJECT") or "js-project-dslabs",
        description="Project for Imagen predict calls.",
    )

    IMAGEN_LOCATION: str = Field(
        default=os.getenv("IMAGEN_LOCATION", "us-central1"),
        description="Region for Imagen predict calls (e.g., us-central1).",
    )

    IMAGEN_MODEL: str = Field(
        default=os.getenv("IMAGEN_MODEL", IMAGEN_MODEL_ID),
        description="Imagen model id (e.g., imagen-4.0-generate-001).",
    )

    BASE_URL: str = Field(
        default=os.getenv("GOOGLE_GENAI_BASE_URL", "https://generativelanguage.googleapis.com/"),
        description="Base URL for public Gemini API (if not using Vertex).",
    )

    GOOGLE_API_KEY: str = Field(
        default=os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY") or "",
        description="API key for public Gemini API (if USE_VERTEX_AI=False).",
    )

    MODEL_DECIDER: str = Field(
        default=os.getenv("MODEL_DECIDER", "gemini-3-flash-preview"),
        description="Model used for deciding routing + search.",
    )

    RETRY_COUNT: int = Field(default=int(os.getenv("GOOGLE_RETRY_COUNT", "2")))
    USE_PERMISSIVE_SAFETY: bool = Field(
        default=os.getenv("USE_PERMISSIVE_SAFETY", "false").lower() == "true"
    )

    ENABLE_THOUGHTS: bool = Field(
        default=os.getenv("ENABLE_THOUGHTS", "false").lower() == "true",
        description="If true, router may request/return Gemini thoughts (debug only).",
    )

    MAX_HISTORY_MESSAGES: int = Field(default=int(os.getenv("MAX_HISTORY_MESSAGES", "30")))
    MAX_CONTEXT_CHARS: int = Field(default=int(os.getenv("MAX_CONTEXT_CHARS", "160000")))
    MAX_MESSAGE_CHARS: int = Field(default=int(os.getenv("MAX_MESSAGE_CHARS", "40000")))
    STRIP_DATA_URLS: bool = Field(default=os.getenv("STRIP_DATA_URLS", "true").lower() == "true")

    IMAGE_MAX_SIZE_MB: float = Field(default=float(os.getenv("GOOGLE_IMAGE_MAX_SIZE_MB", "15.0")))
    IMAGE_MAX_DIMENSION: int = Field(default=int(os.getenv("GOOGLE_IMAGE_MAX_DIMENSION", "2048")))
    IMAGE_COMPRESSION_QUALITY: int = Field(default=int(os.getenv("GOOGLE_IMAGE_COMPRESSION_QUALITY", "85")))
    IMAGE_ENABLE_OPTIMIZATION: bool = Field(
        default=os.getenv("GOOGLE_IMAGE_ENABLE_OPTIMIZATION", "true").lower() == "true"
    )
    IMAGE_PNG_COMPRESSION_THRESHOLD_MB: float = Field(
        default=float(os.getenv("GOOGLE_IMAGE_PNG_COMPRESSION_THRESHOLD_MB", "0.5"))
    )
    IMAGE_ADD_LABELS: bool = Field(default=os.getenv("GOOGLE_IMAGE_ADD_LABELS", "true").lower() == "true")


# ============================================================
# Helpers (OpenAI -> Gemini message mapping)
# ============================================================

def _strip_known_base_url(model_name: Optional[str]) -> Optional[str]:
    if not model_name:
        return model_name
    for base_url in OPENAI_COMPATIBLE_BASE_URLS:
        if model_name.startswith(base_url):
            model_name = model_name[len(base_url):]
            if model_name.startswith("/"):
                model_name = model_name[1:]
            break
    return model_name


def _coerce_messages_to_text(messages: List[Dict[str, Any]]) -> str:
    """
    Minimal safe mapping:
    - Concatenate system + user + assistant messages into a single prompt.
    - Keeps roles to preserve some context.
    """
    out: List[str] = []
    for m in messages or []:
        role = (m.get("role") or "user").strip()
        content = m.get("content")
        if content is None:
            continue

        # content can be str or array for some clients; keep it simple
        if isinstance(content, list):
            # try to join text parts
            parts = []
            for p in content:
                if isinstance(p, dict) and "text" in p:
                    parts.append(str(p["text"]))
                elif isinstance(p, str):
                    parts.append(p)
            content_str = "\n".join(parts).strip()
        else:
            content_str = str(content).strip()

        if not content_str:
            continue
        out.append(f"{role.upper()}:\n{content_str}\n")

    return "\n".join(out).strip() or "USER:\nHello\n"


def _coerce_assistant_messages_to_text(messages: List[Dict[str, Any]]) -> str:
    """
    Concatenate ONLY assistant messages into a single prompt.
    """
    out: List[str] = []
    for m in messages or []:
        if (m.get("role") or "assistant") != "assistant":
            continue
        content = m.get("content")
        if content is None:
            continue
        if isinstance(content, list):
            parts = []
            for p in content:
                if isinstance(p, dict) and "text" in p:
                    parts.append(str(p["text"]))
                elif isinstance(p, str):
                    parts.append(p)
            content_str = "\n".join(parts).strip()
        else:
            content_str = str(content).strip()
        if content_str:
            out.append(content_str)
    return "\n\n".join(out).strip()

def _extract_last_user_text(messages: List[Dict[str, Any]]) -> str:
    if not messages:
        return ""
    for m in reversed(messages):
        if (m.get("role") or "user") != "user":
            continue
        content = m.get("content")
        if isinstance(content, list):
            parts = []
            for p in content:
                if isinstance(p, dict) and "text" in p:
                    parts.append(str(p["text"]))
                elif isinstance(p, str):
                    parts.append(p)
            return "\n".join(parts).strip()
        if isinstance(content, str):
            return content.strip()
    return ""


_DOC_ROUTER_FOLLOWUP = "Which format do you want: pptx, pdf, docx, or png?"


def _default_artifact_type() -> ArtifactType:
    if ARTIFACTS_AUTO_TYPE in ArtifactType._value2member_map_:
        return ArtifactType(ARTIFACTS_AUTO_TYPE)
    return ArtifactType.docx


def _decide_artifact_fast(body: Dict[str, Any]) -> Optional[Tuple[Optional[ArtifactType], Optional[ArtifactMetadata]]]:
    override = body.get("artifact") or {}
    if isinstance(override, dict):
        type_val = (override.get("type") or override.get("artifact_type") or "").strip().lower()
        if type_val in ArtifactType._value2member_map_:
            meta_in = override.get("metadata")
            meta = ArtifactMetadata(**meta_in) if isinstance(meta_in, dict) else None
            return ArtifactType(type_val), meta
        # Explicit artifact requested but no type provided -> default type (generate now)
        if override:
            meta_in = override.get("metadata")
            meta = ArtifactMetadata(**meta_in) if isinstance(meta_in, dict) else None
            return _default_artifact_type(), meta

    type_val = (body.get("artifact_type") or "").strip().lower()
    if type_val in ArtifactType._value2member_map_:
        meta_in = body.get("artifact_metadata")
        meta = ArtifactMetadata(**meta_in) if isinstance(meta_in, dict) else None
        return ArtifactType(type_val), meta
    if "artifact_type" in body and body.get("artifact_type") is None:
        return _default_artifact_type(), None

    text = _extract_last_user_text(body.get("messages") or [])
    if not text:
        return None
    low = text.lower()

    # If user replies only with a format token (e.g., "pdf", "pptx", "docx", "xlsx", "png"), treat it as explicit choice.
    if low.strip() in ArtifactType._value2member_map_:
        return ArtifactType(low.strip()), None

    # Support users pasting JSON like: {"type":"docx","prompt":"...","metadata":{...}}
    if text.strip().startswith("{") and text.strip().endswith("}"):
        try:
            obj = json.loads(text)
            if isinstance(obj, dict):
                t = (obj.get("type") or obj.get("artifact_type") or "").strip().lower()
                if t in ArtifactType._value2member_map_:
                    meta_in = obj.get("metadata")
                    meta = ArtifactMetadata(**meta_in) if isinstance(meta_in, dict) else None
                    return ArtifactType(t), meta
        except Exception:
            pass

    if ARTIFACTS_AUTO_ENABLED and _explicit_artifact_intent(text):
        # Prioritize explicit pdf over other tokens
        if re.search(r"\bpdf\b", low):
            return ArtifactType.pdf, None
        if re.search(r"\b(pptx|powerpoint|slide deck|slides)\b", low):
            return ArtifactType.pptx, None
        if re.search(r"\b(xlsx|excel|spreadsheet|sheet|table)\b", low):
            return ArtifactType.xlsx, None
        if re.search(r"\b(chart|graph|plot)\b", low):
            return ArtifactType.png_chart, None
        if re.search(r"\b(docx|word document|docs|doc\b|proposal|report|document)\b", low):
            return ArtifactType.docx, None
        if re.search(r"\bpng\b", low) or re.search(r"\b(infographic|poster|flyer)\b", low):
            return ArtifactType.png, None
        # Generic doc intent -> do NOT auto-generate; stay in chat
        return None

    return None


def _pick_model(requested_model: Optional[str]) -> str:
    if not requested_model:
        return MODEL_DECIDER
    if requested_model in ("auto", OWUI_MODEL_ID):
        return MODEL_DECIDER
    model = _strip_known_base_url(requested_model)
    if "/" in model:
        model = model.rsplit("/", 1)[-1]
    if model.startswith("models."):
        model = model[len("models."):]
    return model


def _safe_chunk_text_from_genai_response(resp: Any) -> str:
    """
    genai response usually has `.text` convenience property, but keep it defensive.
    """
    txt = getattr(resp, "text", None)
    if isinstance(txt, str) and txt.strip():
        return txt

    # Fallback: parse candidates
    cands = getattr(resp, "candidates", None) or []
    if not cands:
        return ""
    cand0 = cands[0]
    content = getattr(cand0, "content", None)
    parts = getattr(content, "parts", None) or []
    segs: List[str] = []
    for p in parts:
        t = getattr(p, "text", None)
        if t:
            segs.append(t)
    return "".join(segs).strip()


def _extract_last_assistant_text(messages: List[Dict[str, Any]]) -> str:
    if not messages:
        return ""
    for m in reversed(messages):
        if (m.get("role") or "assistant") != "assistant":
            continue
        content = m.get("content")
        if isinstance(content, list):
            parts = []
            for p in content:
                if isinstance(p, dict) and "text" in p:
                    parts.append(str(p["text"]))
                elif isinstance(p, str):
                    parts.append(p)
            return "\n".join(parts).strip()
        if isinstance(content, str):
            return content.strip()
    return ""


def _explicit_artifact_intent(text: str) -> bool:
    if not text:
        return False
    low = text.strip().lower()
    type_noun = re.search(
        r"\b(pdf|docx|docs|doc\b|odf|odt|pptx|powerpoint|slide deck|slides|spreadsheet|excel|xlsx|sheet|table|png|chart|graph|plot)\b",
        low,
    )
    verb = re.search(r"\b(create|generate|make|build|write|draft|prepare|produce|design)\b", low)
    phrase = re.search(r"\b(as a|in a|as an)\s+(pdf|docx|pptx|document|report|proposal)\b", low)
    # Require explicit file-type noun so generic "create a report" stays chat-only.
    return bool((verb and type_noun) or phrase)


def _is_imagen_model(model_id: str) -> bool:
    return model_id == IMAGEN_MODEL_ID


def _is_image_model(model_id: str) -> bool:
    return model_id in IMAGE_IMAGE_MODELS


def _is_image_capable_model(model_id: str) -> bool:
    if not model_id:
        return False
    if model_id == IMAGEN_MODEL_ID:
        return True
    low = model_id.lower()
    return ("image" in low) or ("imagen" in low)


def _extract_images_from_genai_response(resp: Any) -> Tuple[List[str], str]:
    images: List[str] = []
    text_parts: List[str] = []

    txt = getattr(resp, "text", None)
    if isinstance(txt, str) and txt.strip():
        text_parts.append(txt.strip())

    for cand in getattr(resp, "candidates", []) or []:
        content = getattr(cand, "content", None)
        parts = getattr(content, "parts", None) or []
        for part in parts:
            inline = getattr(part, "inline_data", None)
            if inline is not None:
                mime = getattr(inline, "mime_type", None) or "image/png"
                data = getattr(inline, "data", None)
                if isinstance(data, bytes):
                    b64 = base64.b64encode(data).decode("ascii")
                else:
                    b64 = str(data) if data is not None else ""
                if b64:
                    images.append(f"data:{mime};base64,{b64}")
                continue

            part_text = getattr(part, "text", None)
            if part_text:
                text_parts.append(str(part_text))

    return images, "\n".join(text_parts).strip()


# ============================================================
# Pipe (Gemini execution)
# ============================================================

class Pipe:
    _DATA_URL_RE = re.compile(
        r"data:image\/[a-zA-Z0-9.+-]+;base64,[A-Za-z0-9+/=\s]+",
        re.IGNORECASE,
    )

    _IMAGE_REQUEST_RE = re.compile(
        r"\b(generate|create|make|draw|render)\b.*\b(image|picture|photo|png|jpg|jpeg|illustration|logo)\b"
        r"|\b(image|picture|photo|png|jpg|jpeg|illustration|logo)\b.*\b(generate|create|make|draw|render)\b",
        re.IGNORECASE,
    )

    _IMAGE_EDIT_RE = re.compile(
        r"\b(edit|remove|replace|change|inpaint|outpaint|background|mask|erase)\b", re.IGNORECASE
    )

    _SEARCH_HINT_RE = re.compile(
        r"\b(latest|today|now|current|price|stock|news|release|version|score|weather|schedule|who won|breaking)\b",
        re.IGNORECASE,
    )

    def __init__(self) -> None:
        self.valves = Valves()
        self.log = logging.getLogger("gemini_router.pipe")
        self.log.setLevel(logging.INFO)
        self._client: Optional[genai.Client] = None

    # -------------------------
    # Client / auth
    # -------------------------

    def _validate_auth(self) -> None:
        if self.valves.USE_VERTEX_AI:
            if not self.valves.VERTEX_PROJECT:
                raise ValueError("GOOGLE_CLOUD_PROJECT missing (required for USE_VERTEX_AI=true)")
            return
        if not self.valves.GOOGLE_API_KEY:
            raise ValueError("GOOGLE_API_KEY (or GEMINI_API_KEY) missing and USE_VERTEX_AI=false")

    def _get_client(self) -> genai.Client:
        if self._client is not None:
            return self._client
        self._validate_auth()
        if self.valves.USE_VERTEX_AI:
            client = genai.Client(
                vertexai=True,
                project=self.valves.VERTEX_PROJECT,
                location=self.valves.VERTEX_LOCATION,
            )
        else:
            http_opts = types.HttpOptions(api_version="v1alpha", base_url=self.valves.BASE_URL)
            client = genai.Client(api_key=self.valves.GOOGLE_API_KEY, http_options=http_opts)
        self._client = client
        return client

    # -------------------------
    # Utilities
    # -------------------------

    # FIX: do NOT strip by "." because Imagen IDs contain dots.
    def strip_prefix(self, model_name: str) -> str:
        if not model_name:
            return model_name
        model_name = _strip_known_base_url(model_name)
        if "/" in model_name:
            model_name = model_name.rsplit("/", 1)[-1]
        if model_name.startswith("models."):
            model_name = model_name[len("models.") :]
        return model_name

    def _extract_last_user_text(self, body: Dict[str, Any]) -> str:
        messages = body.get("messages", []) or []
        if not messages:
            return ""
        for msg in reversed(messages):
            if (msg.get("role") or "user") != "user":
                continue
            content = msg.get("content", "")
            if isinstance(content, str):
                return content.strip()
            if isinstance(content, list):
                for itm in reversed(content):
                    if isinstance(itm, dict) and itm.get("type") == "text":
                        return (itm.get("text") or "").strip()
        return ""

    def _has_user_image(self, body: Dict[str, Any]) -> bool:
        messages = body.get("messages", []) or []
        for msg in reversed(messages):
            if (msg.get("role") or "user") != "user":
                continue
            content = msg.get("content", "")
            if not isinstance(content, list):
                continue
            for itm in content:
                if isinstance(itm, dict) and itm.get("type") == "image_url":
                    url = ((itm.get("image_url") or {}).get("url")) or ""
                    if isinstance(url, str) and url.startswith("data:image"):
                        return True
        return False

    def _check_image_generation_support(self, model_id: str) -> bool:
        if not IMAGE_MODELS_ENABLED:
            return False
        return _is_image_capable_model(model_id) and model_id in IMAGE_IMAGE_MODELS

    def _check_thinking_support(self, model_id: str) -> bool:
        return not self._check_image_generation_support(model_id)

    def _is_imagen(self, model_id: str) -> bool:
        return IMAGE_MODELS_ENABLED and model_id == IMAGEN_MODEL_ID

    def _looks_like_image_generation(self, text: str) -> bool:
        if not IMAGE_MODELS_ENABLED:
            return False
        return bool(text and self._IMAGE_REQUEST_RE.search(text))

    def _looks_like_web_search(self, text: str) -> bool:
        return bool(text and self._SEARCH_HINT_RE.search(text))

    # -------------------------
    # Decide model / search
    # -------------------------

    async def _decide_model(self, body: Dict[str, Any]) -> str:
        contents = self._extract_last_user_text(body) or "User query."
        contents = self._sanitize_text_for_context(contents)
        client = self._get_client()

        system_instruction = f"""
You are a router that must return ONLY ONE of these model ids:
- gemini-3-flash-preview
- gemini-3-pro-preview
- {IMAGEN_MODEL_ID}

Rules:
- If user requests image generation: return {IMAGEN_MODEL_ID}
- If user requires deep reasoning / multi-step analysis: return gemini-3-pro-preview
- Otherwise: return gemini-3-flash-preview
Return ONLY the model id string.
""".strip()

        cfg = types.GenerateContentConfig(system_instruction=system_instruction)

        async def call():
            return await asyncio.to_thread(
                client.models.generate_content,
                model=self.valves.MODEL_DECIDER,
                contents=contents,
                config=cfg,
            )

        try:
            resp = await self._retry_with_backoff(call)
            mid = _safe_chunk_text_from_genai_response(resp).strip().strip('"').strip("'")
            mid = self.strip_prefix(mid)
            if mid not in INTERNAL_MODEL_IDS:
                if self.valves.MODEL_DECIDER in INTERNAL_MODEL_IDS:
                    return self.valves.MODEL_DECIDER
                return "gemini-3-flash-preview"
            return mid
        except Exception as e:
            self.log.warning("Model decider failed -> fallback flash. err=%s", e)
            if self.valves.MODEL_DECIDER in INTERNAL_MODEL_IDS:
                return self.valves.MODEL_DECIDER
            return "gemini-3-flash-preview"

    async def _decide_search(self, body: Dict[str, Any]) -> bool:
        contents = self._extract_last_user_text(body) or "User query."
        contents = self._sanitize_text_for_context(contents)
        client = self._get_client()

        system_instruction = """
You are a classifier that returns ONLY: true or false.
Return true if the user query clearly needs up-to-date info from the web:
- latest news, sports, stocks, prices, releases, current events, recent incidents
Return false otherwise.
""".strip()

        cfg = types.GenerateContentConfig(system_instruction=system_instruction)

        async def call():
            return await asyncio.to_thread(
                client.models.generate_content,
                model=self.valves.MODEL_DECIDER,
                contents=contents,
                config=cfg,
            )

        try:
            resp = await self._retry_with_backoff(call)
            txt = _safe_chunk_text_from_genai_response(resp).strip().strip('"').strip("'").lower()
            return txt == "true"
        except Exception as e:
            self.log.warning("Search decider failed -> assume false. err=%s", e)
            return False

    # -------------------------
    # Context sanitization
    # -------------------------

    def _sanitize_text_for_context(self, text: str) -> str:
        if not text:
            return ""
        if self.valves.STRIP_DATA_URLS:
            text = self._DATA_URL_RE.sub("[data:image;base64 omitted]", text)
        if len(text) > self.valves.MAX_MESSAGE_CHARS:
            text = text[: self.valves.MAX_MESSAGE_CHARS] + "\n...[truncated]"
        return text

    # -------------------------
    # Content prep (OpenAI-style -> Gemini)
    # -------------------------

    def _process_multimodal_content(self, content_list: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        parts: List[Dict[str, Any]] = []
        for item in content_list:
            if item.get("type") == "text":
                parts.append({"text": self._sanitize_text_for_context(item.get("text", "") or "")})
            elif item.get("type") == "image_url":
                url = (item.get("image_url") or {}).get("url", "") or ""
                if isinstance(url, str) and url.startswith("data:image"):
                    parts.append({"text": "[Image provided]"})
                else:
                    parts.append({"text": "[Image URL not supported, use data:image/... base64]"})
        return parts

    def _prepare_content(self, messages: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], Optional[str]]:
        system_message = next((m.get("content") for m in messages if m.get("role") == "system"), None)
        if isinstance(system_message, str):
            system_message = self._sanitize_text_for_context(system_message)
        else:
            system_message = None

        non_system = [m for m in messages if m.get("role") != "system"]
        non_system = non_system[-self.valves.MAX_HISTORY_MESSAGES :]

        selected: List[Dict[str, Any]] = []
        used_chars = 0

        for msg in reversed(non_system):
            role = msg.get("role")
            content = msg.get("content", "")

            parts: List[Dict[str, Any]] = []
            if isinstance(content, list):
                parts.extend(self._process_multimodal_content(content))
            elif isinstance(content, str):
                parts.append({"text": self._sanitize_text_for_context(content)})
            else:
                continue

            candidate_chars = sum(len(p.get("text", "")) for p in parts if isinstance(p.get("text"), str))
            if selected and (used_chars + candidate_chars) > self.valves.MAX_CONTEXT_CHARS:
                break

            used_chars += candidate_chars
            api_role = "model" if role == "assistant" else "user"
            if parts:
                selected.append({"role": api_role, "parts": parts})

        selected.reverse()
        return selected, system_message

    # -------------------------
    # Image helpers (for image-preview model)
    # -------------------------

    def _optimize_image_for_api(self, image_data: str) -> str:
        if not self.valves.IMAGE_ENABLE_OPTIMIZATION:
            return image_data

        max_size_mb = self.valves.IMAGE_MAX_SIZE_MB
        max_dim = self.valves.IMAGE_MAX_DIMENSION
        base_quality = self.valves.IMAGE_COMPRESSION_QUALITY
        png_threshold = self.valves.IMAGE_PNG_COMPRESSION_THRESHOLD_MB

        try:
            header, encoded = image_data.split(",", 1)
            mime_type = header.split(":")[1].split(";")[0]
            img_bytes = base64.b64decode(encoded)
            original_size_mb = len(img_bytes) / (1024 * 1024)
            if original_size_mb <= max_size_mb:
                return image_data

            with Image.open(io.BytesIO(img_bytes)) as img:
                w, h = img.size
                if w > max_dim or h > max_dim:
                    ratio = min(max_dim / w, max_dim / h)
                    resampling = getattr(getattr(Image, "Resampling", None), "LANCZOS", getattr(Image, "LANCZOS", 1))
                    img = img.resize((int(w * ratio), int(h * ratio)), resampling)

                if img.mode not in ("RGB", "L"):
                    img = img.convert("RGB")

                use_png = (mime_type.lower() == "image/png" and original_size_mb <= png_threshold)
                fmt = "PNG" if use_png else "JPEG"
                out_mime = "image/png" if use_png else "image/jpeg"

                quality_levels = [base_quality, base_quality - 10, base_quality - 20, 40, 25]
                quality_levels = [max(10, min(95, q)) for q in quality_levels]

                for q in quality_levels:
                    buf = io.BytesIO()
                    img.save(buf, format=fmt, quality=q, optimize=True)
                    out_bytes = buf.getvalue()
                    out_mb = len(out_bytes) / (1024 * 1024)
                    if out_mb <= max_size_mb:
                        out_b64 = base64.b64encode(out_bytes).decode("utf-8")
                        return f"data:{out_mime};base64,{out_b64}"

                buf = io.BytesIO()
                img.save(buf, format="JPEG", quality=20, optimize=True)
                out_b64 = base64.b64encode(buf.getvalue()).decode("utf-8")
                return f"data:image/jpeg;base64,{out_b64}"

        except Exception as e:
            self.log.warning("Image optimization failed; using original. err=%s", e)
            return image_data

    async def _build_image_generation_contents(
        self, messages: List[Dict[str, Any]]
    ) -> Tuple[List[Dict[str, Any]], Optional[str]]:
        last_user = next((m for m in reversed(messages) if m.get("role") == "user"), None)
        if not last_user:
            raise ValueError("No user message found")

        content = last_user.get("content", "")
        prompt_text = ""
        images: List[Dict[str, Any]] = []

        def add_image(data_url: str):
            optimized = self._optimize_image_for_api(data_url)
            h, b64 = optimized.split(",", 1)
            mime = h.split(":")[1].split(";")[0]
            images.append({"inline_data": {"mime_type": mime, "data": b64}})

        if isinstance(content, str):
            prompt_text = content
        elif isinstance(content, list):
            for itm in content:
                if isinstance(itm, dict) and itm.get("type") == "text":
                    prompt_text = (prompt_text + " " + (itm.get("text", "") or "")).strip()
                if isinstance(itm, dict) and itm.get("type") == "image_url":
                    url = (itm.get("image_url") or {}).get("url", "") or ""
                    if isinstance(url, str) and url.startswith("data:image"):
                        add_image(url)

        if not prompt_text and images:
            prompt_text = "Generate an image based on the provided context."

        if not prompt_text and not images:
            raise ValueError("No prompt or images provided")

        parts: List[Dict[str, Any]] = [{"text": prompt_text}]
        for idx, img in enumerate(images, start=1):
            if self.valves.IMAGE_ADD_LABELS:
                parts.append({"text": f"[Image {idx}]"})
            parts.append(img)

        return [{"role": "user", "parts": parts}], None

    # -------------------------
    # Web Search Tool + Grounding extraction
    # -------------------------

    def _make_web_search_tool(self):
        tool_cls = getattr(types, "Tool", None)
        if not tool_cls:
            return None

        ews_cls = getattr(types, "EnterpriseWebSearch", None)
        if ews_cls:
            try:
                return tool_cls(enterprise_web_search=ews_cls())
            except Exception:
                pass

        gs_cls = getattr(types, "GoogleSearch", None)
        if gs_cls:
            try:
                return tool_cls(google_search=gs_cls())
            except Exception:
                pass

        return None

    def _extract_grounding_sources(self, grounding_metadata_list: List[Any]) -> List[Dict[str, str]]:
        sources: List[Dict[str, str]] = []
        seen = set()
        for md in grounding_metadata_list:
            chunks = getattr(md, "grounding_chunks", None) or []
            for ch in chunks:
                ctx = getattr(ch, "web", None) or getattr(ch, "retrieved_context", None)
                if not ctx:
                    continue
                url = getattr(ctx, "uri", None) or ""
                title = getattr(ctx, "title", None) or "Source"
                key = (title, url)
                if not url or key in seen:
                    continue
                seen.add(key)
                sources.append({"title": title, "url": url})
        return sources[:10]

    # -------------------------
    # Generation config
    # -------------------------

    def _configure_generation(
        self,
        body: Dict[str, Any],
        system_instruction: Optional[str],
        model_id: str,
        enable_image_generation: bool,
        enable_web_search: bool,
    ) -> types.GenerateContentConfig:
        params: Dict[str, Any] = {
            "temperature": body.get("temperature"),
            "top_p": body.get("top_p"),
            "top_k": body.get("top_k"),
            "max_output_tokens": body.get("max_tokens"),
            "stop_sequences": body.get("stop") or None,
            "system_instruction": system_instruction,
        }

        include_thoughts = bool(body.get("include_thoughts", False))
        if self.valves.ENABLE_THOUGHTS and include_thoughts and self._check_thinking_support(model_id):
            try:
                params["thinking_config"] = types.ThinkingConfig(include_thoughts=True)
            except Exception:
                pass

        if enable_image_generation:
            modality_cls = getattr(types, "Modality", None)
            if modality_cls is not None:
                try:
                    params["response_modalities"] = [modality_cls.TEXT, modality_cls.IMAGE]
                except Exception:
                    params["response_modalities"] = ["TEXT", "IMAGE"]
            else:
                params["response_modalities"] = ["TEXT", "IMAGE"]

        if self.valves.USE_PERMISSIVE_SAFETY:
            try:
                params["safety_settings"] = [
                    types.SafetySetting(category="HARM_CATEGORY_HARASSMENT", threshold="BLOCK_NONE"),
                    types.SafetySetting(category="HARM_CATEGORY_HATE_SPEECH", threshold="BLOCK_NONE"),
                    types.SafetySetting(category="HARM_CATEGORY_SEXUALLY_EXPLICIT", threshold="BLOCK_NONE"),
                    types.SafetySetting(category="HARM_CATEGORY_DANGEROUS_CONTENT", threshold="BLOCK_NONE"),
                ]
            except Exception:
                pass

        if enable_web_search:
            tool = self._make_web_search_tool()
            if tool is not None:
                params.setdefault("tools", []).append(tool)
            else:
                self.log.warning("Web search requested but no supported search tool found in SDK types.*")

        filtered = {k: v for k, v in params.items() if v is not None}
        return types.GenerateContentConfig(**filtered)

    # -------------------------
    # Retry
    # -------------------------

    async def _retry_with_backoff(self, func, *args, **kwargs) -> Any:
        max_retries = self.valves.RETRY_COUNT
        attempt = 0
        last_exc: Optional[Exception] = None

        while attempt <= max_retries:
            try:
                return await func(*args, **kwargs)
            except ServerError as e:
                last_exc = e
                attempt += 1
                if attempt > max_retries:
                    break
                wait = min(2**attempt + (0.1 * attempt), 10)
                self.log.warning("Temporary error. retry in %.1fs (%d/%d): %s", wait, attempt, max_retries, e)
                await asyncio.sleep(wait)
            except Exception:
                raise

        assert last_exc is not None
        raise last_exc

    # -------------------------
    # Stream handler
    # -------------------------

    def _stream_generate(
        self,
        model: str,
        contents: Any,
        gen_cfg: types.GenerateContentConfig,
        include_sources: bool,
    ) -> AsyncIterator[str]:
        q: asyncio.Queue[Optional[str]] = asyncio.Queue()
        loop = asyncio.get_event_loop()

        def worker() -> None:
            grounding_md: List[Any] = []
            try:
                for chunk in self._get_client().models.generate_content_stream(
                    model=model,
                    contents=contents,
                    config=gen_cfg,
                ):
                    cands = getattr(chunk, "candidates", None) or []
                    if cands:
                        md = getattr(cands[0], "grounding_metadata", None)
                        if md:
                            grounding_md.append(md)
                    piece = _safe_chunk_text_from_genai_response(chunk)
                    if piece:
                        loop.call_soon_threadsafe(q.put_nowait, piece)
            except Exception as e:
                loop.call_soon_threadsafe(q.put_nowait, f"\n[stream error: {e}]")
            finally:
                if include_sources:
                    try:
                        sources = self._extract_grounding_sources(grounding_md)
                        # Citations disabled manually
                        # if sources:
                        #     loop.call_soon_threadsafe(
                        #         q.put_nowait,
                        #         "\n\nSources:\n" + "\n".join([f"- {s['title']}: {s['url']}" for s in sources]),
                        #     )
                    except Exception:
                        pass
                loop.call_soon_threadsafe(q.put_nowait, None)

        threading.Thread(target=worker, daemon=True).start()

        async def agen() -> AsyncIterator[str]:
            while True:
                item = await q.get()
                if item is None:
                    break
                yield item

        return agen()

    # -------------------------
    # Imagen 4 helpers
    # -------------------------

    def _get_adc_token_sync(self) -> str:
        quota_project = os.getenv("GOOGLE_CLOUD_QUOTA_PROJECT") or None
        creds, _ = google.auth.default(
            scopes=["https://www.googleapis.com/auth/cloud-platform"],
            quota_project_id=quota_project,
        )
        creds.refresh(GoogleAuthRequest())
        return creds.token

    async def _call_imagen4(self, prompt: str) -> str:
        project = self.valves.IMAGEN_PROJECT
        location = self.valves.IMAGEN_LOCATION
        model = self.valves.IMAGEN_MODEL
        if not project:
            raise RuntimeError("IMAGEN_PROJECT is not set")

        url = (
            f"https://{location}-aiplatform.googleapis.com/v1/projects/"
            f"{project}/locations/{location}/publishers/google/models/{model}:predict"
        )

        token = await asyncio.to_thread(self._get_adc_token_sync)
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        payload = {"instances": [{"prompt": prompt}], "parameters": {"sampleCount": 1}}
        sample_size = os.getenv("IMAGEN_SAMPLE_IMAGE_SIZE", "").strip()
        if sample_size and model.startswith("imagen-4.0"):
            payload["parameters"]["sampleImageSize"] = sample_size

        def _do():
            timeout_sec = int(os.getenv("IMAGEN_TIMEOUT_SEC", "45"))
            r = requests.post(url, headers=headers, json=payload, timeout=timeout_sec)
            if not r.ok:
                try:
                    err = r.json()
                except Exception:
                    err = r.text.strip()
                return {"__error__": {"status": r.status_code, "body": err}}
            return r.json()

        resp = await asyncio.to_thread(_do)
        if "__error__" in resp:
            err = resp["__error__"]
            status = err.get("status")
            body = err.get("body")
            msg = ""
            if isinstance(body, dict):
                msg = (body.get("error") or {}).get("message") or str(body)
            else:
                msg = str(body)
            return f"[Imagen error {status}: {msg}]"
        preds = resp.get("predictions", []) or []
        if not preds:
            return "[Imagen returned no predictions]"

        p0 = preds[0]
        b64 = (
            p0.get("bytesBase64Encoded")
            or p0.get("image", {}).get("bytesBase64Encoded")
            or p0.get("imageBytes")
        )
        mime = p0.get("mimeType") or "image/png"
        if not b64:
            return f"[Imagen response had no image bytes. keys={list(p0.keys())}]"
        return f"![Generated Image](data:{mime};base64,{b64})"

    # -------------------------
    # Main router logic
    # -------------------------

    async def run(
        self, body: Dict[str, Any], base_url: Optional[str] = None
    ) -> Tuple[str, str, bool, List[Dict[str, str]], Optional[AsyncIterator[str]]]:
        request_id = body.get("request_id") or uuid.uuid4().hex[:10]
        requested_model_raw = (body.get("model") or "").strip()
        requested_model = requested_model_raw.lower()
        is_auto = requested_model in ("", "auto", OWUI_MODEL_ID)

        messages = body.get("messages", []) or []

        if ARTIFACTS_ENABLED:
            service = getattr(app.state, "artifact_service", None)
            if service is not None:
                artifact_decision = _decide_artifact_fast(body)
                if artifact_decision is not None:
                    atype, meta = artifact_decision
                    if atype is None:
                        return (_DOC_ROUTER_FOLLOWUP, "document-router", False, [], None)
                    # Always build prompt from full conversation so generated doc contains prior assistant text.
                    last_user_text = self._extract_last_user_text(body)
                    last_assistant_text = _extract_last_assistant_text(messages)

                    if ARTIFACTS_SESSION_ONLY:
                        assistant_text = _coerce_assistant_messages_to_text(messages) or last_assistant_text
                        prompt = assistant_text or last_user_text or "Generate the requested artifact."
                    else:
                        prompt = _coerce_messages_to_text(messages) or last_user_text or "Generate the requested artifact."
                        # If user says "use/add/include the above" and we have assistant text, prefer that as primary content.
                        if last_assistant_text and re.search(r"\b(above|previous|earlier|use this|use above|same content)\b", (last_user_text or "").lower()):
                            prompt = last_assistant_text

                    try:
                        req_meta = meta
                        if req_meta is None:
                            # derive a safe title/filename from prompt
                            raw_title = prompt.strip().split("\n", 1)[0][:80] if prompt else "artifact"
                            safe_title = "".join(ch if ch.isalnum() or ch in (" ", "-", "_") else " " for ch in raw_title).strip()
                            req_meta = ArtifactMetadata(title=safe_title)

                        req = ArtifactGenerateRequest(type=atype, prompt=prompt, metadata=req_meta)
                        res = await service.generate(req)
                        # Use clean filename (no artifact_id prefix) so chat and downloaded file match for search.
                        # Download URL: use res.download_url (absolute if ARTIFACT_PUBLIC_BASE_URL set),
                        # else base_url + path so the link works from the user's browser (saves to Mac/PC).
                        # Build a browser-usable download URL without f-strings (avoids fragile parsing in some builds).
                        res_path = res.download_url or ""
                        if res_path.startswith("http"):
                            download_url = res_path
                        else:
                            download_url = (base_url or "").rstrip("/") + res_path
                        # host.docker.internal only resolves inside Docker; the user's browser runs on the host
                        # and gets ERR_NAME_NOT_RESOLVED. Replace with localhost so the link works on the host.
                        if download_url and "host.docker.internal" in download_url:
                            download_url = download_url.replace("host.docker.internal", "localhost")
                        lines = [
                            f"Artifact ready: {res.filename}",
                            f"Download: {download_url}",
                            f"Artifact ID: `{res.artifact_id}`",
                        ]
                        return ("\n\n".join(lines), f"artifact:{atype.value}", False, [], None)
                    except Exception as e:
                        self.log.exception("artifact generation failed; falling back to chat: %s", e)

        last_user_text = self._extract_last_user_text(body)
        heuristic_model: Optional[str] = None
        if IMAGE_MODELS_ENABLED:
            wants_image = self._looks_like_image_generation(last_user_text)
            wants_edit = self._has_user_image(body) and self._IMAGE_EDIT_RE.search(last_user_text or "")
            if wants_image or wants_edit:
                heuristic_model = IMAGEN_MODEL_ID

        if is_auto:
            if heuristic_model:
                # Image already identified — only need search decision
                decided_model = heuristic_model
                needs_search_ai = await self._decide_search(body)
            else:
                # Fire both LLM decisions concurrently instead of sequentially
                decided_model, needs_search_ai = await asyncio.gather(
                    self._decide_model(body),
                    self._decide_search(body),
                )
            needs_search = self._looks_like_web_search(last_user_text) or needs_search_ai
        else:
            decided_model = heuristic_model or self.strip_prefix(requested_model_raw)
            needs_search = self._looks_like_web_search(last_user_text)

        if is_auto:
            used_model = decided_model
        else:
            used_model = self.strip_prefix(requested_model_raw)
            
            # Pipe-Specific Backend Mapping
            if "viewership" in used_model:
                used_model = "gemini-3-flash-preview"
                self.log.info("REQ %s | Viewership Pipe detected -> Forcing backend to gemini-3-pro-preview", request_id)
            elif "revenue" in used_model:
                used_model = "gemini-3-flash-preview"
                self.log.info("REQ %s | Revenue Pipe detected -> Using backend gemini-3-flash-preview", request_id)

            if used_model not in INTERNAL_MODEL_IDS:
                # Fallback to a decided model only if the explicit model is invalid.
                if decided_model in INTERNAL_MODEL_IDS:
                    used_model = decided_model
                else:
                    used_model = await self._decide_model(body)

        self.log.info(
            "REQ %s | requested=%s | auto=%s | decided_model=%s | used_model=%s | search=%s",
            request_id,
            requested_model_raw,
            is_auto,
            decided_model,
            used_model,
            needs_search,
        )

        stream = bool(body.get("stream", False))

        #if self._is_imagen(used_model):
        #    stream = False
        #    prompt = last_user_text or "Generate an image."
        #    img_md = await self._call_imagen4(prompt)
        #    return (img_md, used_model, False, [], None)
        #
        #supports_image = self._check_image_generation_support(used_model)
        #if supports_image:
        #    contents, system_instruction = await self._build_image_generation_contents(messages)
        #else:
        contents, system_instruction = self._prepare_content(messages)
            
        # Pipe-Specific Identity Assignment
        if "revenue" in requested_model_raw.lower():
            system_instruction = (system_instruction or "") + "\n\nYou are an expert Revenue Analyst. Your primary duty is to analyze financial metrics using the tools provided to you. Focus solely on revenue, earnings, and financial performance."
        elif "viewership" in requested_model_raw.lower():
            system_instruction = (system_instruction or "") + "\n\nYou are an expert Viewership Analyst. Your primary duty is to analyze audience metrics using the tools provided to you. Focus solely on TV viewership, ratings, reach, and audience share."

        if not contents:
            return ("Error: No valid message content found", used_model, needs_search, [], None)

        gen_cfg = self._configure_generation(
            body=body,
            system_instruction=system_instruction,
            model_id=used_model,
            enable_image_generation=False,
            enable_web_search=(needs_search and not False),
        )

        #if supports_image:
        stream = False

        if stream:
            return ("", used_model, needs_search, [], self._stream_generate(used_model, contents, gen_cfg, True))

        try:
            resp = await self._retry_with_backoff(
                lambda: asyncio.to_thread(
                    self._get_client().models.generate_content,
                    model=used_model,
                    contents=contents,
                    config=gen_cfg,
                )
            )
        except Exception as e:
            self.log.warning("REQ non-stream failed. retry without web search tool. err=%s", e)
            try:
                self.log.info("REQ %s | Retrying without web search tool", request_id)

                gen_cfg_no_search = self._configure_generation(
                    body=body,
                    system_instruction=system_instruction,
                    model_id=used_model,
                    enable_image_generation=False,
                    enable_web_search=False,
                )
                self.log.debug("REQ %s | Generation config created (no search): temp=%.2f, max_tokens=%s",
                               request_id,
                               body.get("temperature", 0.0),
                               body.get("max_tokens", "default"))

                self.log.info("REQ %s | Calling Gemini API: model=%s, enable_search=False",
                              request_id, used_model)

                resp = await asyncio.to_thread(
                    self._get_client().models.generate_content,
                    model=used_model,
                    contents=contents,
                    config=gen_cfg_no_search,
                )

                self.log.info("REQ %s | Gemini API call succeeded (retry without search)",
                              request_id)
                needs_search = False

            except Exception as e2:
                self.log.exception("REQ %s | Non-stream retry failed: %s", request_id, e2)
                self.log.error("REQ %s | Model=%s, EnableSearch=False, Error=%s",
                               request_id, used_model, type(e2).__name__)
                return (f"Error generating content: {e2}", used_model, needs_search, [], None)

            # ============================================================================
            # RESPONSE VALIDATION & PARSING
            # ============================================================================

            # Check if response has candidates
        if not getattr(resp, "candidates", None):
            self.log.error("REQ %s | No candidates returned by Gemini", request_id)
            self.log.debug("REQ %s | Response object: %s", request_id, type(resp))
            return ("[No candidates returned by Gemini]", used_model, needs_search, [], None)

        self.log.info("REQ %s | Response has %d candidate(s)",
                      request_id, len(resp.candidates))

        # Get first candidate
        cand = resp.candidates[0]

        # Check finish reason
        finish_reason = getattr(cand, "finish_reason", None)
        if finish_reason:
            self.log.info("REQ %s | Finish reason: %s", request_id, finish_reason)

        # Check for safety blocks
        safety_ratings = getattr(cand, "safety_ratings", None)
        if safety_ratings:
            blocked = [r for r in safety_ratings if getattr(r, "blocked", False)]
            if blocked:
                self.log.warning("REQ %s | %d safety rating(s) blocked content",
                                 request_id, len(blocked))
                for rating in blocked:
                    self.log.debug("REQ %s | Blocked: category=%s, probability=%s",
                                   request_id,
                                   getattr(rating, "category", "unknown"),
                                   getattr(rating, "probability", "unknown"))

        # Extract grounding metadata and sources
        md = getattr(cand, "grounding_metadata", None)
        if md:
            self.log.info("REQ %s | Grounding metadata present", request_id)

        sources = self._extract_grounding_sources([md] if md else [])
        if sources:
            self.log.info("REQ %s | Extracted %d grounding source(s)",
                          request_id, len(sources))
            for idx, src in enumerate(sources, 1):
                self.log.debug("REQ %s | Source %d: %s (%s)",
                               request_id, idx, src.get("title"), src.get("url"))
        else:
            self.log.debug("REQ %s | No grounding sources found", request_id)

        # Extract parts from response
        parts = getattr(getattr(cand, "content", None), "parts", []) or []
        self.log.info("REQ %s | Response has %d part(s)", request_id, len(parts))

        # Process parts
        answer_segments: List[str] = []
        generated_images: List[str] = []

        show_thoughts = self.valves.ENABLE_THOUGHTS and bool(body.get("include_thoughts", False))
        if show_thoughts:
            self.log.debug("REQ %s | Thinking mode enabled, will include thoughts", request_id)

        for idx, part in enumerate(parts):
            part_type = "unknown"

            # Check if it's a thought
            if getattr(part, "thought", False):
                part_type = "thought"
                if not show_thoughts:
                    self.log.debug("REQ %s | Part %d: Skipping thought (hidden)",
                                   request_id, idx)
                    continue
                else:
                    self.log.debug("REQ %s | Part %d: Including thought", request_id, idx)

            # Check if it's text
            if getattr(part, "text", None):
                part_type = "text"
                text_length = len(part.text)
                self.log.debug("REQ %s | Part %d: Text content (%d chars)",
                               request_id, idx, text_length)
                answer_segments.append(part.text)

            # Check if it's an image
            elif getattr(part, "inline_data", None):
                part_type = "image"
                mime = part.inline_data.mime_type
                data = part.inline_data.data

                # Calculate image size
                if isinstance(data, bytes):
                    data_size = len(data)
                elif isinstance(data, str):
                    data_size = len(data)
                else:
                    data_size = 0

                self.log.info("REQ %s | Part %d: Generated image (mime=%s, size=%d bytes)",
                              request_id, idx, mime, data_size)

                url = f"data:{mime};base64,{data}"
                generated_images.append(f"![Generated Image]({url})")

            else:
                self.log.warning("REQ %s | Part %d: Unknown part type (no text or inline_data)",
                                 request_id, idx)

        # Combine answer segments
        #final_answer = "".join(answer_segments).strip()
        final_answer = re.sub(r'\s*\[\d+\]', '', "".join(answer_segments)).strip()

        self.log.info("REQ %s | Answer segments: %d, Total length: %d chars",
                      request_id, len(answer_segments), len(final_answer))
        self.log.info("REQ %s | Generated images: %d", request_id, len(generated_images))

        # Add generated images to answer
        if generated_images:
            self.log.debug("REQ %s | Appending %d image(s) to answer",
                           request_id, len(generated_images))
            final_answer += ("\n\n" if final_answer else "") + "\n\n".join(generated_images)

        # Add sources to answer
        if sources:
            self.log.debug("REQ %s | Citations disabled, omitting %d source(s) from answer",
                           request_id, len(sources))
            # final_answer += "\n\nSources:\n" + "\n".join([f"- {s['title']}: {s['url']}" for s in sources])

        # Final validation
        if not final_answer:
            self.log.error("REQ %s | Final answer is empty!", request_id)
            self.log.error("REQ %s | Parts count: %d, Answer segments: %d, Images: %d",
                           request_id, len(parts), len(answer_segments), len(generated_images))

            # Log detailed part info for debugging
            for idx, part in enumerate(parts):
                self.log.error("REQ %s | Part %d details: thought=%s, has_text=%s, has_inline=%s",
                               request_id, idx,
                               getattr(part, "thought", False),
                               bool(getattr(part, "text", None)),
                               bool(getattr(part, "inline_data", None)))
        else:
            self.log.info("REQ %s | Successfully generated response (%d chars)",
                          request_id, len(final_answer))

        # Log final summary
        self.log.info("REQ %s | SUMMARY: model=%s, search=%s, sources=%d, images=%d, length=%d",
                      request_id, used_model, needs_search, len(sources),
                      len(generated_images), len(final_answer))


        return (final_answer or "[No content generated]", used_model, needs_search, sources, None)


pipe_instance = Pipe()

# ============================================================
# OPTIONAL: Mount Artifact routes
# IMPORTANT: do this AFTER `app` exists
# ============================================================

if ARTIFACTS_ENABLED:
    try:
        from artifact.routes import init_artifact_routes  # your artifact/routes.py
        init_artifact_routes(app)  # your current signature: (app: FastAPI) -> None
        log.info("Artifacts enabled (mounted artifact routes).")
    except Exception as e:
        # Fail fast: artifacts are part of startup expectation when enabled.
        raise RuntimeError(f"Failed to mount artifact routes: {e}") from e
else:
    log.info("Artifacts disabled (ARTIFACTS_ENABLED=false).")


# ============================================================
# Routes
# ============================================================

@app.get("/healthz")
async def healthz():
    return {
        "status": "ok",
        "service": "gemini-router",
        "vertex_ai": USE_VERTEX_AI,
        "model_decider": MODEL_DECIDER,
        "artifacts_enabled": ARTIFACTS_ENABLED,
    }


@app.get("/v1/models")
async def list_models():
    return {
        "object": "list",
        "data": [
            {
                "id": OWUI_MODEL_ID,
                "object": "model",
                "created": None,
                "owned_by": "gemini-router",
                "display_name": OWUI_MODEL_DISPLAY,
            },
            {
                "id": "gemini-revenue-pipe",
                "object": "model",
                "created": None,
                "owned_by": "gemini-router",
                "display_name": "Gemini - Revenue Agent",
            },
            {
                "id": "gemini-viewership-pipe",
                "object": "model",
                "created": None,
                "owned_by": "gemini-router",
                "display_name": "Gemini - Viewership Agent",
            },
            {
                "id": "gemini-3-flash-preview",
                "object": "model",
                "created": None,
                "owned_by": "gemini-router",
                "display_name": "gemini-3-flash-preview",
            },
            {
                "id": "gemini-3-pro-preview",
                "object": "model",
                "created": None,
                "owned_by": "gemini-router",
                "display_name": "gemini-3-pro-preview",
            }
        ],
    }


@app.post("/v1/chat/completions")
async def chat_completions(request: Request, body: Dict[str, Any] = Body(...)):
    created = int(time.time())
    completion_id = f"chatcmpl-{uuid.uuid4().hex[:24]}"

    try:
        base_url = str(request.base_url).rstrip("/")
        start_time = time.time()
        for attempt in range(3):
            text, used_model, used_search, sources, stream_iter = await pipe_instance.run(body, base_url=base_url)
            if text != "[No content generated]" and text != "[No candidates returned by Gemini]":
                break
                
            elapsed_time = time.time() - start_time
            if elapsed_time > 60:
                log.warning("chat_completions: Generation retries exceeded 60 seconds (took %.1fs). Breaking loop.", elapsed_time)
                text = "The generation process took too long and timed out. Could you please retry your query?"
                stream_iter = None
                break
                
            if attempt < 2:
                log.warning("chat_completions: No content generated, retrying (attempt %d/2)...", attempt + 1)
                await asyncio.sleep(1)
        else:
            text = "I couldn't generate a proper response after a few tries. Could you please rephrase or retry your prompt?"
            stream_iter = None
    except Exception as e:
        log.exception("chat_completions failed: %s", e)
        raise HTTPException(status_code=500, detail=str(e))

    # Streaming (OpenAI SSE style)
    if stream_iter is not None:

        async def sse():
            # initial role chunk
            first = {
                "id": completion_id,
                "object": "chat.completion.chunk",
                "created": created,
                "model": OWUI_MODEL_ID,
                "choices": [{"index": 0, "delta": {"role": "assistant"}, "finish_reason": None}],
            }
            yield f"data: {json.dumps(first)}\n\n"

            # Pre-build fixed parts of the per-chunk JSON once; only the content
            # value is variable, so json.dumps is called only on that string
            # (which handles escaping) rather than re-serialising the full dict.
            _head = (
                f'{{"id":"{completion_id}","object":"chat.completion.chunk",'
                f'"created":{created},"model":"{OWUI_MODEL_ID}",'
                f'"choices":[{{"index":0,"delta":{{"content":'
            )
            _tail = '},"finish_reason":null}]}}'

            async for chunk in stream_iter:
                yield f"data: {_head}{json.dumps(chunk)}{_tail}\n\n"

            last = {
                "id": completion_id,
                "object": "chat.completion.chunk",
                "created": created,
                "model": OWUI_MODEL_ID,
                "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
            }
            yield f"data: {json.dumps(last)}\n\n"
            yield "data: [DONE]\n\n"

        return StreamingResponse(sse(), media_type="text/event-stream")

    # Non-stream response (OpenAI style)
    resp = {
        "id": completion_id,
        "object": "chat.completion",
        "created": created,
        "model": OWUI_MODEL_ID,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": text},
                "finish_reason": "stop",
            }
        ],
        "router": {
            "used_model": used_model,
            "web_search_enabled": used_search,
            "grounded": bool(sources),
        },
    }
    return JSONResponse(resp)


@app.post("/v1/gemini/router")
async def legacy_gemini_router(request: Request, body: Dict[str, Any] = Body(...)):
    """
    Your older non-OpenAI endpoint (kept for compatibility).
    """
    body.setdefault("model", OWUI_MODEL_ID)
    body.setdefault("stream", False)
    base_url = str(request.base_url).rstrip("/")
    start_time = time.time()
    
    for attempt in range(3):
        text, used_model, used_search, sources, _ = await pipe_instance.run(body, base_url=base_url)
        if text != "[No content generated]" and text != "[No candidates returned by Gemini]":
            break
            
        elapsed_time = time.time() - start_time
        if elapsed_time > 60:
            log.warning("legacy_gemini_router: Generation retries exceeded 60 seconds. Breaking loop.")
            text = "The generation process took too long and timed out. Could you please refine your query and try again?"
            break
            
        if attempt < 2:
            await asyncio.sleep(1)
    else:
        text = "I couldn't generate a proper response after a few tries. Could you please rephrase or retry your prompt?"

    return JSONResponse(
        {
            "content": text,
            "used_model": used_model,
            "web_search": used_search,
            "grounded": bool(sources),
        }
    )


# ============================================================
# Local dev runner
# ============================================================

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=int(os.getenv("PORT", "8001")),
        reload=True,
    )
