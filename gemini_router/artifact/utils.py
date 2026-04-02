"""Shared helpers for artifact module."""
from __future__ import annotations

from urllib.parse import quote


def content_disposition_attachment(filename: str) -> str:
    """Build RFC 2183/5987 Content-Disposition for attachment download.
    Supports Unicode via filename*=UTF-8'' and ASCII fallback for legacy clients.
    """
    s = (filename or "download").replace("\r", "").replace("\n", " ").strip() or "download"
    ascii_safe = "".join(c if ord(c) < 128 else "_" for c in s)
    ascii_safe = ascii_safe.replace("\\", "\\\\").replace('"', '\\"')
    encoded = quote(s, safe="")
    return f'attachment; filename="{ascii_safe}"; filename*=UTF-8\'\'{encoded}'
