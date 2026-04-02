# vertex_call.py
from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from threading import Lock
from typing import Any, Dict, Optional

import httpx
import google.auth
from google.auth.credentials import Credentials
from google.auth.transport.requests import Request as GoogleAuthRequest


@dataclass
class VertexResult:
    status_code: int
    latency_ms: float
    traffic_type: Optional[str]
    text_preview: str
    error: Optional[str]


_ADC_SCOPES = ["https://www.googleapis.com/auth/cloud-platform"]
_TOKEN_REFRESH_SKEW = timedelta(seconds=60)
_token_lock = Lock()
_cached_creds: Optional[Credentials] = None


def _token_expires_soon(creds: Credentials) -> bool:
    expiry = getattr(creds, "expiry", None)
    if expiry is None:
        return True
    if getattr(expiry, "tzinfo", None) is None:
        expiry = expiry.replace(tzinfo=timezone.utc)
    return expiry <= (datetime.now(timezone.utc) + _TOKEN_REFRESH_SKEW)


def get_access_token() -> str:
    """
    Uses ADC (Application Default Credentials).
    Make sure you can run:
      gcloud auth application-default login
    or on GKE: Workload Identity / service account is configured.
    """
    global _cached_creds
    with _token_lock:
        if _cached_creds is None:
            _cached_creds, _ = google.auth.default(scopes=_ADC_SCOPES)

        if not _cached_creds.token or _token_expires_soon(_cached_creds):
            _cached_creds.refresh(GoogleAuthRequest())

    if not _cached_creds or not _cached_creds.token:
        raise RuntimeError("Failed to obtain access token from ADC.")
    return _cached_creds.token


def build_priority_headers(mode: str) -> Dict[str, str]:
    """
    mode:
      - "none"             -> Standard PayGo (no priority headers)
      - "priority_spill"   -> Provisioned default + spill to Priority (Shared-Request-Type=priority)
      - "priority_only"    -> Force Priority PayGo only (Request-Type=shared + Shared-Request-Type=priority)
    """
    mode = (mode or "none").strip().lower()
    headers: Dict[str, str] = {}

    if mode in {"priority_spill", "priority_only"}:
        headers["X-Vertex-AI-LLM-Shared-Request-Type"] = "priority"

    if mode == "priority_only":
        headers["X-Vertex-AI-LLM-Request-Type"] = "shared"

    return headers


def build_endpoint(project: str, model: str) -> str:
    # Priority PayGo supports GLOBAL endpoint only
    return (
        "https://aiplatform.googleapis.com/v1/projects/"
        f"{project}/locations/global/publishers/google/models/{model}:generateContent"
    )


def build_body(prompt: str, max_output_tokens: int) -> Dict[str, Any]:
    return {
        "contents": [
            {
                "role": "user",
                "parts": [{"text": prompt}],
            }
        ],
        "generationConfig": {
            "maxOutputTokens": max_output_tokens,
            "temperature": 0.2,
        },
    }


async def call_vertex_generate_content(
    project: str,
    model: str,
    prompt: str,
    mode: str,
    max_output_tokens: int = 256,
    timeout_s: float = 60.0,
) -> VertexResult:
    start = time.perf_counter()
    try:
        token = get_access_token()
    except Exception as e:
        return VertexResult(
            status_code=0,
            latency_ms=(time.perf_counter() - start) * 1000,
            traffic_type=None,
            text_preview="",
            error=f"auth_failed: {e}",
        )

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json; charset=utf-8",
    }
    headers.update(build_priority_headers(mode))

    url = build_endpoint(project, model)
    body = build_body(prompt, max_output_tokens)

    async with httpx.AsyncClient(timeout=timeout_s) as client:
        try:
            r = await client.post(url, headers=headers, json=body)
        except Exception as e:
            return VertexResult(
                status_code=0,
                latency_ms=(time.perf_counter() - start) * 1000,
                traffic_type=None,
                text_preview="",
                error=f"request_failed: {e}",
            )

    latency_ms = (time.perf_counter() - start) * 1000

    traffic_type = None
    text_preview = ""
    err = None

    if r.headers.get("content-type", "").startswith("application/json"):
        data = r.json()
        usage = data.get("usageMetadata") or {}
        traffic_type = usage.get("trafficType") or usage.get("traffic_type")

        try:
            cands = data.get("candidates") or []
            if cands:
                parts = (((cands[0] or {}).get("content") or {}).get("parts") or [])
                if parts and isinstance(parts[0], dict):
                    text_preview = (parts[0].get("text") or "")[:120]
        except Exception:
            pass

        if r.status_code >= 400:
            msg = None
            if isinstance(data, dict):
                msg = ((data.get("error") or {}).get("message")) or str(data)[:200]
            err = msg
    else:
        if r.status_code >= 400:
            err = (r.text or "")[:200]

    return VertexResult(
        status_code=r.status_code,
        latency_ms=latency_ms,
        traffic_type=traffic_type,
        text_preview=text_preview,
        error=err,
    )
