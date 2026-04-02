import os, re, json, uuid, time, base64
from io import BytesIO
from typing import List, Tuple, Dict, Any, Optional, Union

import httpx
from fastapi import FastAPI, HTTPException, Request, File, UploadFile, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
from urllib.parse import urlparse, urlunparse, parse_qs, unquote

# -----------------------------
# OPTIONAL: load .env if present
# -----------------------------
try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

# -----------------------------
# OPTIONAL: WEBP/PNG/JPG normalize
# -----------------------------
try:
    from PIL import Image, ImageOps  # pillow
    PIL_OK = True
except Exception:
    PIL_OK = False

# -----------------------------
# Defaults (non-secret only — API keys MUST be set via environment / .env)
# -----------------------------
DEFAULTS = {
    "APP_VERSION": "build-2025-11-09",

    # GPT-5 family (Responses route) — set AZ_GPT5_KEY, AZ_GPT5MINI_KEY, AZ_NANO_KEY in env
    "AZ_GPT5_URL": "https://ds-uat-gpt-image-instance-eastus2.openai.azure.com/openai/deployments/gpt-5/responses?api-version=2025-01-01-preview",
    "AZ_GPT5MINI_URL": "https://ds-uat-gpt-image-instance-eastus2.openai.azure.com/openai/deployments/gpt-5-mini/responses?api-version=2025-01-01-preview",
    "AZ_NANO_URL": "https://ds-uat-gpt-image-instance-eastus2.openai.azure.com/openai/deployments/gpt-5-nano/responses?api-version=2025-01-01-preview",

    # Images (generation + edits) — set AZ_IMG_KEY in env
    "AZ_IMG_BASE": "https://ds-uat-gpt-image-instance-eastus2.openai.azure.com",
    "AZ_IMG_DEPLOY": "image-1",
    "AZ_IMG_VERSION": "2025-04-01-preview",
    "AZ_IMG_SIZE": "1024x1024",

    # Global minimum output tokens for ALL models
    "MIN_OUTPUT_TOKENS": "16384",

    # Max bytes per input image enforced pre-upload (50 MB)
    "MAX_IMAGE_BYTES": str(50 * 1024 * 1024),
}


def env(name: str) -> str:
    val = os.getenv(name)
    if val is not None:
        return val
    if name in DEFAULTS:
        return DEFAULTS[name]
    return ""

# -----------------------------
# Config
# -----------------------------
APP_VERSION = env("APP_VERSION")

AZ_GPT5_URL      = env("AZ_GPT5_URL")
AZ_GPT5_KEY      = env("AZ_GPT5_KEY")

AZ_GPT5MINI_URL  = env("AZ_GPT5MINI_URL")
AZ_GPT5MINI_KEY  = env("AZ_GPT5MINI_KEY")

AZ_NANO_URL      = env("AZ_NANO_URL")
AZ_NANO_KEY      = env("AZ_NANO_KEY")

AZ_IMG_BASE      = env("AZ_IMG_BASE")
AZ_IMG_DEPLOY    = env("AZ_IMG_DEPLOY") or "image-1"
AZ_IMG_VERSION   = env("AZ_IMG_VERSION") or "2025-04-01-preview"
AZ_IMG_KEY       = env("AZ_IMG_KEY")
AZ_IMG_SIZE      = env("AZ_IMG_SIZE") or "1024x1024"

MIN_OUTPUT_TOKENS = int(env("MIN_OUTPUT_TOKENS") or "16384")
MAX_IMAGE_BYTES   = int(env("MAX_IMAGE_BYTES") or str(50 * 1024 * 1024))

MODEL_MAP: Dict[str, Tuple[Optional[str], Optional[str]]] = {
    "gpt-5":      (AZ_GPT5_URL, AZ_GPT5_KEY),
    "gpt-5-mini": (AZ_GPT5MINI_URL, AZ_GPT5MINI_KEY),
    "gpt-5-nano": (AZ_NANO_URL, AZ_NANO_KEY),
}

# -----------------------------
# Image constraints
# -----------------------------
ALLOWED_EDIT_SIZES: List[Tuple[int, int]] = [(1024, 1024), (1024, 1536), (1536, 1024)]
ALLOWED_EDIT_SIZE_STR = {f"{w}x{h}" for (w, h) in ALLOWED_EDIT_SIZES}
QUALITY_ENUM = {"low", "medium", "high"}

def _parse_size(s: Optional[str]) -> Optional[Tuple[int, int]]:
    if not s:
        return None
    try:
        w, h = s.lower().split("x")
        return (int(w), int(h))
    except Exception:
        return None

def _nearest_allowed_size_for_aspect(w: int, h: int) -> Tuple[int, int]:
    if w <= 0 or h <= 0:
        return (1024, 1024)
    ar = w / h
    if ar > 1.15:
        return (1536, 1024)
    elif ar < 0.87:
        return (1024, 1536)
    return (1024, 1024)

# -----------------------------
# FastAPI app
# -----------------------------
app = FastAPI(title="Chat Router (Azure)", version=APP_VERSION)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], allow_methods=["*"], allow_headers=["*"], allow_credentials=True
)

# -----------------------------
# Schemas
# -----------------------------
class ChatMessage(BaseModel):
    role: str
    content: Any

class ChatRequest(BaseModel):
    model: str = "auto"
    messages: List[ChatMessage]
    functions: Optional[List[dict]] = None
    function_call: Optional[Union[str, dict]] = None
    temperature: Optional[float] = None
    top_p: Optional[float] = None
    max_tokens: Optional[int] = None
    n: Optional[int] = 1
    stop: Optional[Union[str, List[str]]] = None
    stream: bool = False
    debug: bool = False
    user: Optional[str] = None

class ImageGenerationRequest(BaseModel):
    model: str = Field(default="gpt-image-1")
    prompt: str
    size: Optional[str] = AZ_IMG_SIZE
    n: Optional[int] = 1
    response_format: Optional[str] = "url"  # or "b64_json"
    quality: Optional[str] = "high"

class ImageEditJSON(BaseModel):
    prompt: str
    # SINGLE (legacy)
    image_url: Optional[str] = None
    mask_url: Optional[str] = None
    image_b64: Optional[str] = None
    mask_b64: Optional[str] = None
    # BATCH / COMPOSITE
    images_url: Optional[List[str]] = None
    masks_url: Optional[List[str]] = None
    images_b64: Optional[List[str]] = None
    masks_b64: Optional[List[str]] = None
    composite: Optional[bool] = False
    primary_index: Optional[int] = 0

    size: Optional[str] = AZ_IMG_SIZE
    n: Optional[int] = 1
    response_format: Optional[str] = "url"  # or "b64_json"
    quality: Optional[str] = "high"

# -----------------------------
# Helpers: history + transforms
# -----------------------------
def _content_parts_to_text(content: Any) -> str:
    """Flatten Open WebUI/OpenAI content (string/list/dict) to a single string."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        out = []
        for part in content:
            if isinstance(part, dict):
                if "text" in part and isinstance(part["text"], str):
                    if part["text"].strip():
                        out.append(part["text"].strip())
                elif part.get("type") == "text" and isinstance(part.get("text"), str):
                    if part["text"].strip():
                        out.append(part["text"].strip())
        return "\n".join(out).strip()
    if isinstance(content, dict):
        if "text" in content and isinstance(content["text"], str):
            return content["text"].strip()
        if "content" in content:
            return _content_parts_to_text(content["content"])
    return ""

def _extract_text_from_response(resp: Dict[str, Any]) -> str:
    out = resp.get("output")
    if isinstance(out, list) and out:
        t = _content_parts_to_text(out[0].get("content"))
        if t:
            return t
    if isinstance(resp.get("output_text"), str) and resp["output_text"].strip():
        return resp["output_text"].strip()
    choices = resp.get("choices") or []
    if choices:
        msg = choices[0].get("message") or {}
        t = _content_parts_to_text(msg.get("content"))
        if t:
            return t
        t2 = _content_parts_to_text(choices[0].get("content"))
        if t2:
            return t2
    return ""

def process_chat_input(input_list: List[Dict[str, Any]]) -> Tuple[str, List[Dict[str, str]], str]:
    """
    Safely handles Open WebUI 'content parts' (list of dicts).
    Always converts to string before regex to avoid TypeError.
    """
    latest_user_query = ""
    domain_name = ""
    chat_history_for_model: List[Dict[str, str]] = []

    domain_regex = re.compile(r"\*\*Domain:\*\*\s*(.+)")
    file_regex = re.compile(r"\*\*File:\*\*\s*(.+)")
    file_query_regex = re.compile(r"\*\*File:\*\*\s*(.+?)\n\*\*Query:\*\*\s*(.+)", re.DOTALL)

    if not input_list:
        return "", [], ""

    latest_message_dict = input_list[-1]
    raw_content = latest_message_dict.get('content')
    raw_content_string = _content_parts_to_text(raw_content)
    latest_role = latest_message_dict.get('role')

    history_marker_start = "<chat_history>\n"
    history_marker_end = "\n</chat_history>"

    if latest_role == 'user' and isinstance(raw_content_string, str) and history_marker_start in raw_content_string:
        try:
            start = raw_content_string.index(history_marker_start) + len(history_marker_start)
            end = raw_content_string.rindex(history_marker_end)
            chat_history_string = raw_content_string[start:end]

            current_role: Optional[str] = None
            current_content_lines: List[str] = []
            for line in chat_history_string.splitlines():
                if line.startswith("USER: "):
                    if current_role:
                        chat_history_for_model.append({'role': current_role, 'content': "\n".join(current_content_lines)})
                    current_role = "user"
                    current_content_lines = [line[len("USER: "):].strip()]
                elif line.startswith("ASSISTANT: "):
                    if current_role:
                        chat_history_for_model.append({'role': current_role, 'content': "\n".join(current_content_lines)})
                    current_role = "assistant"
                    current_content_lines = [line[len("ASSISTANT: "):].strip()]
                else:
                    if current_role:
                        current_content_lines.append(line.strip())
            if current_role:
                chat_history_for_model.append({'role': current_role, 'content': "\n".join(current_content_lines)})
        except ValueError:
            for m in input_list[:-1]:
                role_raw = m.get('role')
                role = 'model' if role_raw == 'assistant' else role_raw
                if role in ('user', 'model'):
                    chat_history_for_model.append({'role': role, 'content': _content_parts_to_text(m.get('content'))})
    else:
        for m in input_list[:-1]:
            role_raw = m.get('role')
            role = 'model' if role_raw == 'assistant' else role_raw
            if role in ('user', 'model'):
                chat_history_for_model.append({'role': role, 'content': _content_parts_to_text(m.get('content'))})

    if input_list and input_list[-1].get('role') == 'user':
        latest_user_query = raw_content_string

    match_file_query = file_query_regex.search(latest_user_query or "") if latest_user_query else None
    if match_file_query:
        domain_name = match_file_query.group(1).strip()
        latest_user_query = match_file_query.group(2).strip()
    else:
        match_domain = domain_regex.search(latest_user_query or "")
        match_file = file_regex.search(latest_user_query or "")
        if match_domain:
            domain_name = match_domain.group(1).strip()
        elif match_file:
            domain_name = match_file.group(1).strip()

    if not domain_name:
        for msg in reversed(chat_history_for_model):
            content_text = msg.get('content') or ""
            m1 = file_query_regex.search(content_text)
            m2 = file_regex.search(content_text)
            m3 = domain_regex.search(content_text)
            if m1:
                domain_name = m1.group(1).strip(); break
            elif m2:
                domain_name = m2.group(1).strip(); break
            elif m3:
                domain_name = m3.group(1).strip(); break

    return latest_user_query, chat_history_for_model, domain_name

def _to_openai_messages(parsed_history: List[Dict[str, str]], latest_query: str) -> List[Dict[str, Any]]:
    msgs: List[Dict[str, Any]] = [{"role": "system", "content": "You are a helpful assistant."}]
    #print(parsed_history)
    for m in parsed_history:
        role = "assistant" if m["role"] == "model" else m["role"]
        if role in ("user", "assistant"):
            msgs.append({"role": role, "content": m["content"]})
    msgs.append({"role": "user", "content": latest_query})
    #print(msgs)
    return msgs

def _to_responses_input(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for m in messages:
        c = m.get("content")
        text = c if isinstance(c, str) else _content_parts_to_text(c)
        out.append({
            "role": m.get("role", "user"),
            "content": [{"type": "input_text", "text": text or ""}],
        })
    return out

def _endpoint_kind(url: str) -> str:
    u = (url or "").lower()
    if "/responses" in u:
        return "responses"
    if "/chat/completions" in u:
        return "chat"
    return "unknown"

def _switch_endpoint(url: str) -> Optional[str]:
    if not url: return None
    if "/chat/completions" in url:
        return url.replace("/chat/completions", "/responses")
    if "/responses" in url:
        return url.replace("/responses", "/chat/completions")
    return None

# -----------------------------
# HTTP helpers
# -----------------------------
async def _post_json(url: str, headers: dict, payload: dict) -> dict:
    async with httpx.AsyncClient(timeout=120) as client:
        r = await client.post(url, headers=headers, json=payload)
        if r.status_code >= 400:
            try:
                err = r.json()
                raise HTTPException(status_code=r.status_code, detail=json.dumps(err))
            except Exception:
                raise HTTPException(status_code=r.status_code, detail=r.text)
        try:
            return r.json()
        except Exception:
            raise HTTPException(status_code=502, detail="Upstream returned non-JSON body.")

async def _post_json_with_timeout(url: str, headers: dict, payload: dict, timeout_s: int) -> dict:
    async with httpx.AsyncClient(timeout=timeout_s) as client:
        r = await client.post(url, headers=headers, json=payload)
        if r.status_code >= 400:
            try:
                err = r.json()
                raise HTTPException(status_code=r.status_code, detail=json.dumps(err))
            except Exception:
                raise HTTPException(status_code=r.status_code, detail=r.text)
        try:
            return r.json()
        except Exception:
            raise HTTPException(status_code=502, detail="Upstream returned non-JSON body.")

async def _post_multipart(url: str, headers: dict, data: Dict[str, Any], files: List[tuple]) -> dict:
    h = {k: v for k, v in headers.items() if k.lower() != "content-type"}
    async with httpx.AsyncClient(timeout=300) as client:
        r = await client.post(url, headers=h, data=data, files=files)
        if r.status_code >= 400:
            try:
                err = r.json()
                raise HTTPException(status_code=r.status_code, detail=json.dumps(err))
            except Exception:
                raise HTTPException(status_code=r.status_code, detail=r.text)
        try:
            return r.json()
        except Exception:
            raise HTTPException(status_code=502, detail="Upstream returned non-JSON body (multipart).")

async def _get_limited(url: str, max_bytes: int = MAX_IMAGE_BYTES) -> bytes:
    try:
        async with httpx.AsyncClient(timeout=120) as client:
            async with client.stream("GET", url) as r:
                r.raise_for_status()
                total = 0
                chunks = []
                async for chunk in r.aiter_bytes():
                    total += len(chunk)
                    if total > max_bytes:
                        raise HTTPException(status_code=413, detail=f"Image exceeds {max_bytes} bytes limit.")
                    chunks.append(chunk)
                return b"".join(chunks)
    except httpx.HTTPStatusError as e:
        raise HTTPException(status_code=e.response.status_code, detail=f"Failed to fetch image URL (status {e.response.status_code}).")
    except httpx.RequestError as e:
        raise HTTPException(status_code=400, detail=f"Failed to fetch image URL: {str(e)}")

# -----------------------------
# Image utils: normalization & checks
# -----------------------------
def _err_if_pil_missing():
    if not PIL_OK:
        raise HTTPException(status_code=500, detail="Image editing requires Pillow; please install 'Pillow'.")

def _data_url_to_bytes(data_url: str) -> Tuple[bytes, str]:
    if not data_url.lower().startswith("data:"):
        raise HTTPException(status_code=400, detail="Invalid data URL.")
    try:
        header, b64 = data_url.split(",", 1)
        mime = header[5:].split(";")[0]
        raw = base64.b64decode(b64, validate=True)
        return raw, mime or "application/octet-stream"
    except Exception:
        raise HTTPException(status_code=400, detail="Malformed data URL.")

def _origin_host_from_headers(request: Request) -> Optional[str]:
    """
    Prefer the UI's Origin (or Referer) host to absolutize /api/files or /_next/image URLs.
    """
    origin = request.headers.get("origin") or ""
    if origin:
        return origin.rstrip("/")
    referer = request.headers.get("referer") or ""
    if referer:
        p = urlparse(referer)
        if p.scheme and p.netloc:
            return f"{p.scheme}://{p.netloc}"
    return None

def _join_origin_path(origin: str, path: str) -> str:
    # origin like https://openwebui.example.com, path like /api/files/abc
    if not origin:
        return path
    return origin.rstrip("/") + (path if path.startswith("/") else "/" + path)

def _absolutize_or_unwrap(src: str, request: Request) -> str:
    """
    Make relative URLs absolute against the UI origin (if present) and unwrap Next.js /_next/image proxy.
    This avoids resolving against the router host, which caused 404/500s in clustered setups.
    """
    s = (src or "").strip()
    if not s:
        return s

    # data/base64 stay as-is
    if s.lower().startswith("data:"):
        return s

    # Determine preferred base: UI origin > router base_url
    ui_origin = _origin_host_from_headers(request)
    router_origin = str(request.base_url).rstrip("/")

    # Next.js image proxy e.g. /_next/image?url=%2Fapi%2Ffiles%2Fabc
    if s.startswith("/_next/image"):
        try:
            parsed = urlparse(s)
            q = parse_qs(parsed.query)
            u = q.get("url", [None])[0]
            if u:
                u_dec = unquote(u)
                if u_dec.startswith("//"):
                    # protocol-relative; keep scheme from the UI (or router if no UI)
                    scheme = (urlparse(ui_origin).scheme if ui_origin else urlparse(router_origin).scheme) or "https"
                    return f"{scheme}:{u_dec}"
                if u_dec.startswith("/"):
                    base = ui_origin or router_origin
                    return _join_origin_path(base, u_dec)
                # already absolute
                return u_dec
            # No url param; fallback to make this absolute for completeness
            base = ui_origin or router_origin
            return _join_origin_path(base, s)
        except Exception:
            base = ui_origin or router_origin
            return _join_origin_path(base, s)

    # protocol-relative
    if s.startswith("//"):
        scheme = (urlparse(ui_origin).scheme if ui_origin else urlparse(router_origin).scheme) or "https"
        return f"{scheme}:{s}"

    # relative path (e.g., /api/files/…)
    if s.startswith("/"):
        base = ui_origin or router_origin
        return _join_origin_path(base, s)

    # absolute already
    return s

async def _any_image_source_to_bytes(src: str) -> Tuple[bytes, str]:
    s = (src or "").strip()
    if not s:
        raise HTTPException(status_code=400, detail="Empty image source.")
    lower = s.lower()
    if lower.startswith("file://") or lower.startswith("blob:"):
        raise HTTPException(status_code=400, detail="Unsupported image URL scheme (file/blob). Send http(s) or data/base64.")
    if lower.startswith("http://") or lower.startswith("https://"):
        b = await _get_limited(s, MAX_IMAGE_BYTES)
        return b, "application/octet-stream"
    if lower.startswith("data:"):
        b, mime = _data_url_to_bytes(s)
        if len(b) > MAX_IMAGE_BYTES:
            raise HTTPException(status_code=413, detail="Image exceeds 50 MB limit.")
        return b, mime
    try:
        b = base64.b64decode(s, validate=True)
        if len(b) > MAX_IMAGE_BYTES:
            raise HTTPException(status_code=413, detail="Image exceeds 50 MB limit.")
        return b, "application/octet-stream"
    except Exception:
        raise HTTPException(status_code=400, detail="Unrecognized image source; must be URL, data URL, or base64.")

def _choose_target_size(img_w: int, img_h: int, requested: Optional[str]) -> Tuple[int, int]:
    req = _parse_size(requested)
    if req and f"{req[0]}x{req[1]}" in ALLOWED_EDIT_SIZE_STR:
        return req
    return _nearest_allowed_size_for_aspect(img_w, img_h)

def _normalize_png_exact(image_bytes: bytes, requested_size: Optional[str]) -> Tuple[bytes, str, Tuple[int, int]]:
    _err_if_pil_missing()
    try:
        im = Image.open(BytesIO(image_bytes))
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid image bytes (cannot open).")
    im = im.convert("RGBA")
    target_w, target_h = _choose_target_size(im.width, im.height, requested_size)
    bg = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
    fitted = ImageOps.contain(im, (target_w, target_h), method=Image.LANCZOS)
    off_x = (target_w - fitted.width) // 2
    off_y = (target_h - fitted.height) // 2
    bg.paste(fitted, (off_x, off_y))
    out = BytesIO()
    bg.save(out, format="PNG")
    data = out.getvalue()
    if len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="Normalized image exceeds 50 MB limit.")
    return data, "image/png", (target_w, target_h)

def _validate_mask_png(mask_bytes: bytes, expect_size: Tuple[int, int]) -> Tuple[bytes, str]:
    _err_if_pil_missing()
    try:
        mk = Image.open(BytesIO(mask_bytes))
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid mask bytes (cannot open).")
    if mk.mode != "RGBA":
        mk = mk.convert("RGBA")
    if (mk.width, mk.height) != expect_size:
        raise HTTPException(status_code=400, detail="Mask dimensions must match the image exactly.")
    out = BytesIO()
    mk.save(out, format="PNG")
    data = out.getvalue()
    if len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="Mask image exceeds 50 MB limit.")
    return data, "image/png"

def _make_full_transparent_mask(w: int, h: int) -> Tuple[bytes, str, str]:
    _err_if_pil_missing()
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    out = BytesIO()
    img.save(out, format="PNG")
    return out.getvalue(), "image/png", "mask.png"

def _to_data_url(b64: str, mime: str = "image/png") -> str:
    return f"data:{mime};base64,{b64}"

async def _urls_to_b64_if_needed(result: Dict[str, Any], want_b64: bool) -> Dict[str, Any]:
    if not want_b64:
        return result
    data = result.get("data")
    if not isinstance(data, list):
        return result
    out_data = []
    async with httpx.AsyncClient(timeout=180) as client:
        for item in data:
            if isinstance(item, dict) and item.get("b64_json"):
                out_data.append(item); continue
            url = item.get("url") if isinstance(item, dict) else None
            if not url:
                out_data.append(item); continue
            try:
                resp = await client.get(url)
                resp.raise_for_status()
                b64 = base64.b64encode(resp.content).decode("utf-8")
                out_data.append({"b64_json": b64})
            except Exception:
                out_data.append(item)
    result["data"] = out_data
    return result

def _b64_to_urls_if_needed(result: Dict[str, Any], want_url: bool) -> Dict[str, Any]:
    if not want_url:
        return result
    data = result.get("data")
    if not isinstance(data, list):
        return result
    out_data = []
    for item in data:
        if isinstance(item, dict):
            if item.get("url"):
                out_data.append(item); continue
            b64 = item.get("b64_json")
            if b64:
                out_data.append({"url": _to_data_url(b64)})
                continue
        out_data.append(item)
    result["data"] = out_data
    return result

async def _ensure_image_format(result: Dict[str, Any], response_format: str) -> Dict[str, Any]:
    rf = (response_format or "url").lower()
    if rf == "b64_json":
        return await _urls_to_b64_if_needed(result, True)
    return _b64_to_urls_if_needed(result, True)

# -----------------------------
# Image streaming helpers
# -----------------------------
def _sse_json(obj: dict) -> bytes:
    return f"data: {json.dumps(obj, separators=(',',':'))}\n\n".encode("utf-8")

async def _stream_markdown_sse(markdown: str, model_name: str):
    rid = f"chatcmpl-{uuid.uuid4()}"
    ts = int(time.time())
    yield _sse_json({
        "id": rid, "object": "chat.completion.chunk", "created": ts, "model": model_name,
        "choices": [{"index": 0, "delta": {"role": "assistant"}}]
    })
    CHUNK = 800
    for i in range(0, len(markdown), CHUNK):
        part = markdown[i:i+CHUNK]
        yield _sse_json({
            "id": rid, "object": "chat.completion.chunk", "created": ts, "model": model_name,
            "choices": [{"index": 0, "delta": {"content": part}}]
        })
    yield _sse_json({
        "id": rid, "object": "chat.completion.chunk", "created": ts, "model": model_name,
        "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]
    })
    yield b"data: [DONE]\n\n"

async def _stream_error_sse(message: str, model_name: str):
    rid = f"chatcmpl-{uuid.uuid4()}"
    ts = int(time.time())
    yield _sse_json({
        "id": rid, "object": "chat.completion.chunk", "created": ts, "model": model_name,
        "choices": [{"index": 0, "delta": {"role": "assistant"}}]
    })
    yield _sse_json({
        "id": rid, "object": "chat.completion.chunk", "created": ts, "model": model_name,
        "choices": [{"index": 0, "delta": {"content": f"Error: {message}"}}]
    })
    yield _sse_json({
        "id": rid, "object": "chat.completion.chunk", "created": ts, "model": model_name,
        "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]
    })
    yield b"data: [DONE]\n\n"

# -----------------------------
# Intent + attachments
# -----------------------------
def _looks_like_image_prompt(text: str) -> bool:
    t = (text or "").lower()
    keywords = (
        "image", "picture", "photo", "icon", "logo", "poster", "wallpaper",
        "draw", "illustration", "sketch", "render", "generate an image",
        "create an image", "edit this", "remove background", "change color",
        "swap", "merge", "combine", "composite", "inpaint", "mask",
        "superimpose", "overlay"
    )
    return any(k in t for k in keywords)

def _looks_like_composite(text: str) -> bool:
    t = (text or "").lower()
    patterns = ("transfer", "swap", "superimpose", "overlay", "merge", "combine", "from image", "to image")
    return any(p in t for p in patterns)

_MARKDOWN_IMG_RE = re.compile(r'!\[[^\]]*\]\(([^)]+)\)')

def _extract_markdown_image_urls(s: str) -> List[str]:
    if not s:
        return []
    return [m for m in _MARKDOWN_IMG_RE.findall(s) if isinstance(m, str) and m.strip()]

def _extract_image_attachments_from_openai_messages(messages: List[Dict[str, Any]]) -> List[str]:
    """Scan ALL user messages; handle common part shapes + plain data URLs."""
    if not messages:
        return []
    out: List[str] = []
    for msg in messages:
        if (msg.get("role") or "").lower() != "user":
            continue
        content = msg.get("content")
        if isinstance(content, list):
            for part in content:
                if not isinstance(part, dict):
                    continue
                ptype = part.get("type")
                if ptype == "image_url":
                    if isinstance(part.get("image_url"), dict) and isinstance(part["image_url"].get("url"), str):
                        out.append(part["image_url"]["url"])
                    elif isinstance(part.get("url"), str):
                        out.append(part["url"])
                    elif isinstance(part.get("image_url"), str):
                        out.append(part["image_url"])
                if ptype in ("image", "input_image"):
                    if isinstance(part.get("image_url"), dict) and isinstance(part["image_url"].get("url"), str):
                        out.append(part["image_url"]["url"])
                    elif isinstance(part.get("data"), str):
                        out.append(part["data"])
                if isinstance(part.get("url"), str):
                    out.append(part["url"])
        elif isinstance(content, str) and content.strip().lower().startswith("data:"):
            out.append(content.strip())
    return [s for s in out if isinstance(s, str) and s.strip()]

# -----------------------------
# Images: Azure callers
# -----------------------------
def _img_base() -> str:
    if not AZ_IMG_BASE:
        raise HTTPException(status_code=500, detail="AZ_IMG_BASE not set.")
    return AZ_IMG_BASE.rstrip("/")

def _img_headers_json() -> dict:
    if not AZ_IMG_KEY:
        raise HTTPException(status_code=500, detail="AZ_IMG_KEY not set.")
    return {"Accept": "application/json", "Content-Type": "application/json", "api-key": AZ_IMG_KEY}

def _img_headers_multipart() -> dict:
    if not AZ_IMG_KEY:
        raise HTTPException(status_code=500, detail="AZ_IMG_KEY not set.")
    return {"Accept": "application/json", "api-key": AZ_IMG_KEY}

async def call_azure_image_generation(prompt: str, size: str, n: int, response_format: str = "url", quality: str = "high") -> dict:
    url = f"{_img_base()}/openai/deployments/{AZ_IMG_DEPLOY}/images/generations?api-version={AZ_IMG_VERSION}"
    headers = _img_headers_json()
    payload: Dict[str, Any] = {"prompt": prompt, "size": size, "n": n}
    if quality and quality.lower() in QUALITY_ENUM:
        payload["quality"] = quality.lower()
    res = await _post_json_with_timeout(url, headers, payload, timeout_s=300)
    return await _ensure_image_format(res, response_format)

async def call_azure_image_edit_multipart(
    prompt: str,
    size: str,
    n: int,
    primary_image: Tuple[bytes, str, str],
    mask_png: Optional[Tuple[bytes, str, str]],
    reference_images: Optional[List[Tuple[bytes, str, str]]] = None,
    response_format: str = "url",
    quality: str = "high",
) -> dict:
    """
    Sends multipart:
      - 'image' (primary)
      - optional 'mask' (PNG, same size)
      - optional additional 'image' parts for references (composite)
    """
    url = f"{_img_base()}/openai/deployments/{AZ_IMG_DEPLOY}/images/edits?api-version={AZ_IMG_VERSION}"
    headers = _img_headers_multipart()
    data = {"prompt": prompt, "size": size, "n": str(n), "input_fidelity": "high"}
    if quality and quality.lower() in QUALITY_ENUM:
        data["quality"] = quality.lower()

    files: List[tuple] = []
    files.append(("image[]", (primary_image[2], primary_image[0], primary_image[1])))
    if mask_png:
        files.append(("mask", (mask_png[2], mask_png[0], mask_png[1])))
    if reference_images:
        for ref in reference_images:
            files.append(("image[]", (ref[2], ref[0], ref[1])))
    #print("Uploaded files")
    #for file in files:
    #    print(file[1][0], file[1][2])

    res = await _post_multipart(url, headers, data, files)
    return await _ensure_image_format(res, response_format)

# -----------------------------
# Smart LLM caller (Responses first)
# -----------------------------
async def call_azure_chat_smart(
    full_url: str, api_key: str, messages: List[Dict[str, Any]],
    temperature: Optional[float], top_p: Optional[float],
    openai_max_tokens: Optional[int], model_name: str
) -> dict:
    if not full_url or not api_key:
        raise HTTPException(status_code=500, detail="Chat backend not configured.")

    kind = _endpoint_kind(full_url)
    headers = {"Content-Type": "application/json", "Accept": "application/json", "api-key": api_key}

    budget = int(openai_max_tokens) if openai_max_tokens is not None else MIN_OUTPUT_TOKENS
    if budget < MIN_OUTPUT_TOKENS:
        budget = MIN_OUTPUT_TOKENS

    if kind == "responses":
        payload: Dict[str, Any] = {"input": _to_responses_input(messages), "max_output_tokens": budget}
        if temperature is not None:
            payload["temperature"] = float(temperature)
        if top_p is not None:
            payload["top_p"] = float(top_p)
    else:
        payload = {
            "messages": messages,
            "stream": False,
            "response_format": {"type": "text"},
            "max_completion_tokens": budget,
        }
        if temperature is not None:
            payload["temperature"] = float(temperature)
        if top_p is not None:
            payload["top_p"] = float(top_p)

    return await _post_json(full_url, headers, payload)

async def invoke_with_second_chance(
    full_url: str, api_key: str, messages: List[Dict[str, Any]],
    temperature: Optional[float], top_p: Optional[float],
    openai_max_tokens: Optional[int], model_name: str
) -> dict:
    raw = await call_azure_chat_smart(full_url, api_key, messages, temperature, top_p, openai_max_tokens, model_name)
    if _extract_text_from_response(raw).strip():
        return raw
    alt = _switch_endpoint(full_url)
    if alt:
        raw2 = await call_azure_chat_smart(alt, api_key, messages, temperature, top_p, openai_max_tokens, model_name)
        if _extract_text_from_response(raw2).strip():
            return raw2
    if openai_max_tokens and openai_max_tokens < (MIN_OUTPUT_TOKENS * 2):
        bigger = max(MIN_OUTPUT_TOKENS * 2, int(openai_max_tokens * 2))
        raw3 = await call_azure_chat_smart(full_url, api_key, messages, temperature, top_p, bigger, model_name)
        return raw3
    return raw

# -----------------------------
# Routes
# -----------------------------
@app.get("/")
async def root():
    return {"status": "ok", "service": "chat-router", "version": APP_VERSION, "min_output_tokens": MIN_OUTPUT_TOKENS}

@app.get("/healthz")
async def health():
    return {"ok": True, "version": APP_VERSION}

@app.get("/v1/models")
async def list_models():
    return {
        "object": "list",
        "data": [
            {"id": "gpt-5", "object": "model", "owned_by": "azure"},
            {"id": "gpt-5-mini", "object": "model", "owned_by": "azure"},
            {"id": "gpt-5-nano", "object": "model", "owned_by": "azure"},
            {"id": "gpt-image-1", "object": "model", "owned_by": "azure"},
            {"id": "image-1", "object": "model", "owned_by": "azure"},
            {"id": "auto", "object": "router", "owned_by": "router"},
        ]
    }

@app.post("/v1/chat/completions")
async def chat(body: ChatRequest, request: Request):
    #print("Body", body)
    #print("Request", request)

    model_name_req = (body.model or "auto").lower()
    messages_in = [(m.model_dump() if hasattr(m, "model_dump") else m) for m in body.messages]

    # Open WebUI title fast-path
    last_content_any = messages_in[-1].get("content", "") if messages_in else ""
    last_content_text = _content_parts_to_text(last_content_any)
    if isinstance(last_content_text, str) and "<chat_history>" in last_content_text:
        return {
            "id": f"chatcmpl-title-{uuid.uuid4()}",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": model_name_req,
            "choices": [{"index": 0, "message": {"role": "assistant", "content": "New Chat"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
        }

    latest_query, parsed_history, _ = process_chat_input(messages_in)
    #print("Input messages")
    #print(messages_in)

    #print("Parsed history")
    #print(parsed_history)
    if not latest_query:
        latest_query = last_content_text

    if model_name_req == "auto":
        chosen = "gpt-5-mini"
        if AZ_GPT5MINI_URL and AZ_GPT5MINI_KEY and latest_query:
            try:
                nano_prompt = f"""Return a json with the model name and a boolean indicating whether image needs to be edited or generated for the query given below based on the instructions provided.
                <JSON_Schema>
                {{
                    "properties": {{
                        "model": {{
                            "type": "string",
                            "enum": ["gpt-5", "gpt-5-mini", "gpt-image-1"]
                        }},
                        "image_task": {{
                            "type": "boolean"
                        }}
                    }},
                    "required": [
                        "model",
                        "image_task"
                    ]
                }}
                </JSON_Schema>
                <Instructions>
                Model: gpt-5
                When: The query requires explaining or doing research on complex topics or analysing, descrbing images or some input data

                Model: gpt-5-mini
                When: The query is generic, requires less thought, for simple follow ups or paraphrasing queries, generating a prompt for some task
                If the user asks to generate a prompt for generating or editing image, it is not an image task rather a text generation task

                Model: gpt-image-1
                When: The query requires generating an image, editing an image or compositing one or more images as references

                Identify the intent of user from the prompt and return the json as per the schema provided
                </Instructions>

                <Query>
                {latest_query}
                </Query>
                """
                #nano_prompt = f"Classify this as SIMPLE or COMPLEX and reply with exactly one of those words:\n\n{latest_query}"
                nano_msgs = [{"role": "user", "content": nano_prompt}]
                nano_raw = await invoke_with_second_chance(AZ_GPT5MINI_URL, AZ_GPT5MINI_KEY, nano_msgs, None, None, 8192, "gpt-5-mini")
                nano_text = _extract_text_from_response(nano_raw).strip() #.upper()
                nano_json = json.loads(nano_text)
                chosen = nano_json["model"].lower() #"gpt-5" if "COMPLEX" in nano_text else "gpt-5-mini"
                image_task_infered = nano_json["image_task"]
            except Exception as e:
                #print("Nano error:", e)
                chosen = "gpt-5" if len(latest_query.split()) > 18 else "gpt-5-mini"
                image_task_infered = False
        else:
            #print("Nano not available")
            chosen = "gpt-5" if len(latest_query.split()) > 18 else "gpt-5-mini"
            image_task_infered = False
        model_name = chosen
    else:
        model_name = model_name_req

    # msgs = _to_openai_messages(parsed_history, latest_query)
    msgs = messages_in

    # Detect attachments (parts) + markdown fallback on the last user turn
    attachments = _extract_image_attachments_from_openai_messages(messages_in)
    if not attachments:
        attachments = _extract_markdown_image_urls(last_content_text) or []

    # Make URLs absolute / unwrap proxies (prefer UI origin)
    abs_attachments: List[str] = [_absolutize_or_unwrap(s, request) for s in attachments]

    # Image task triggers
    image_task = (
        model_name_req in ("gpt-image-1", "image-1") or
        (model_name_req == "auto" and image_task_infered) # (_looks_like_image_prompt(latest_query) or len(abs_attachments) > 0))
    )

    if image_task:
        try:
            # Force streaming disable for images
            body.stream = False

            composite = len(abs_attachments) > 1 and _looks_like_composite(latest_query)
            batch = (len(abs_attachments) > 1 and not composite)
            size_default = AZ_IMG_SIZE if AZ_IMG_SIZE in ALLOWED_EDIT_SIZE_STR else "1024x1024"
            
            #print("Image gen: body.stream", body.stream)

            # GENERATION
            if len(abs_attachments) == 0:
                img = await call_azure_image_generation(
                    prompt=latest_query,
                    size=size_default,
                    n=1,
                    response_format="url",
                    quality="high",
                )
                url = (img.get("data", [{}])[0].get("url") or "")
                if not url:
                    b64 = (img.get("data", [{}])[0].get("b64_json") or "")
                    if b64:
                        url = f"data:image/png;base64,{b64}"
                content_md = f"![generated image]({url})" if url else "Image generated."

                if body.stream:
                    #print("Streaming image")
                    return StreamingResponse(
                        _stream_markdown_sse(content_md, "gpt-image-1"),
                        media_type="text/event-stream",
                        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
                    )

                out = {
                    "id": f"chatcmpl-img-{uuid.uuid4()}",
                    "object": "chat.completion",
                    "created": int(time.time()),
                    "model": "gpt-image-1",
                    "choices": [{
                        "index": 0,
                        "message": {"role": "assistant", "content": content_md},
                        "finish_reason": "stop"
                    }],
                    "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
                }
                if body.debug:
                    #print("Debug:", img)
                    out["raw_upstream"] = img
                return JSONResponse(out)

            # Normalize ALL attachments to PNG allowed sizes
            normalized_images: List[Tuple[bytes, str, str, Tuple[int, int]]] = []
            for i, src in enumerate(abs_attachments):
                raw, _mime = await _any_image_source_to_bytes(src)
                png_bytes, mime, (w, h) = _normalize_png_exact(raw, None)
                normalized_images.append((png_bytes, mime, f"image_{i}.png", (w, h)))

            # COMPOSITE: primary + references
            if composite:
                primary = normalized_images[0]
                refs = [ (b, m, n) for (b, m, n, _sz) in normalized_images[1:] ]
                primary_size = primary[3]
                size_str = f"{primary_size[0]}x{primary_size[1]}"
                # Auto full-frame mask if none supplied
                mask_tuple = _make_full_transparent_mask(primary_size[0], primary_size[1])
                res = await call_azure_image_edit_multipart(
                    prompt=latest_query,
                    size=size_str,
                    n=1,
                    primary_image=(primary[0], primary[1], primary[2]),
                    mask_png=None, #mask_tuple,
                    reference_images=refs,
                    response_format="url",
                    quality="high"
                )
                first = (res.get("data", [{}])[0] if isinstance(res.get("data"), list) else {})
                url = first.get("url") or (first.get("b64_json") and f"data:image/png;base64,{first['b64_json']}")
                content_md = f"![edited image]({url})" if url else "Composite edit complete."

                if body.stream:
                    return StreamingResponse(
                        _stream_markdown_sse(content_md, "gpt-image-1"),
                        media_type="text/event-stream",
                        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
                    )

                out = {
                    "id": f"chatcmpl-img-{uuid.uuid4()}",
                    "object": "chat.completion",
                    "created": int(time.time()),
                    "model": "gpt-image-1",
                    "choices": [{"index": 0, "message": {"role": "assistant", "content": content_md}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
                }
                if body.debug:
                    out["raw_upstream"] = res
                return JSONResponse(out)

            # BATCH: one call per image
            if batch:
                md_lines: List[str] = []
                raw_payloads: List[dict] = []
                for (png_bytes, mime, name, (w, h)) in normalized_images:
                    mask_tuple = _make_full_transparent_mask(w, h)
                    res = await call_azure_image_edit_multipart(
                        prompt=latest_query,
                        size=f"{w}x{h}",
                        n=1,
                        primary_image=(png_bytes, mime, name),
                        mask_png=None, #mask_tuple,
                        reference_images=None,
                        response_format="url",
                        quality="high"
                    )
                    first = (res.get("data", [{}])[0] if isinstance(res.get("data"), list) else {})
                    url = first.get("url") or (first.get("b64_json") and f"data:image/png;base64,{first['b64_json']}")
                    if url:
                        md_lines.append(f"- ![edit]({url})")
                    raw_payloads.append(res)

                content_md = "Batch edits:\n" + ("\n".join(md_lines) if md_lines else "- (no images)")

                if body.stream:
                    return StreamingResponse(
                        _stream_markdown_sse(content_md, "gpt-image-1"),
                        media_type="text/event-stream",
                        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
                    )

                out = {
                    "id": f"chatcmpl-img-{uuid.uuid4()}",
                    "object": "chat.completion",
                    "created": int(time.time()),
                    "model": "gpt-image-1",
                    "choices": [{"index": 0, "message": {"role": "assistant", "content": content_md}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
                }
                if body.debug:
                    out["raw_upstream"] = raw_payloads
                return JSONResponse(out)

            # SINGLE EDIT
            png_bytes, mime, name, (w, h) = normalized_images[0]
            mask_tuple = _make_full_transparent_mask(w, h)
            res = await call_azure_image_edit_multipart(
                prompt=latest_query,
                size=f"{w}x{h}",
                n=1,
                primary_image=(png_bytes, mime, name),
                mask_png=None, #mask_tuple,
                reference_images=None,
                response_format="url",
                quality="high"
            )
            first = (res.get("data", [{}])[0] if isinstance(res.get("data"), list) else {})
            url = first.get("url") or (first.get("b64_json") and f"data:image/png;base64,{first['b64_json']}")
            content_md = f"![edited image]({url})" if url else "Edit complete."

            if body.stream:
                #print("Streaming image")
                return StreamingResponse(
                    _stream_markdown_sse(content_md, "gpt-image-1"),
                    media_type="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
                )

            out = {
                "id": f"chatcmpl-img-{uuid.uuid4()}",
                "object": "chat.completion",
                "created": int(time.time()),
                "model": "gpt-image-1",
                "choices": [{"index": 0, "message": {"role": "assistant", "content": content_md}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
            }

            if body.debug:
                #print("Debug:", res)
                out["raw_upstream"] = res
            return JSONResponse(out)

        except HTTPException as he:
            if body.stream:
                msg = he.detail if isinstance(he.detail, str) else json.dumps(he.detail)
                return StreamingResponse(
                    _stream_error_sse(msg, "gpt-image-1"),
                    media_type="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
                )
            return JSONResponse({"error": f"image-task failed: {str(he)}"}, status_code=500)
        except Exception as e:
            if body.stream:
                return StreamingResponse(
                    _stream_error_sse(str(e), "gpt-image-1"),
                    media_type="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
                )
            return JSONResponse({"error": f"image-task failed: {str(e)}"}, status_code=500)

    # ----- TEXT PATH (gpt-5 family) – unchanged
    #if model_name_req == "auto":
    #    chosen = "gpt-5-mini"
    #    if AZ_NANO_URL and AZ_NANO_KEY and latest_query:
    #        try:
    #            nano_prompt = f"Classify this as SIMPLE or COMPLEX and reply with exactly one of those words:\n\n{latest_query}"
    #            nano_msgs = [{"role": "user", "content": nano_prompt}]
    #            nano_raw = await invoke_with_second_chance(AZ_NANO_URL, AZ_NANO_KEY, nano_msgs, None, None, 64, "gpt-5-nano")
    #            nano_text = _extract_text_from_response(nano_raw).strip().upper()
    #            chosen = "gpt-5" if "COMPLEX" in nano_text else "gpt-5-mini"
    #        except Exception as e:
    #            #print("Nano error:", e)
    #            chosen = "gpt-5" if len(latest_query.split()) > 18 else "gpt-5-mini"
    #    else:
    #        #print("Nano not available")
    #        chosen = "gpt-5" if len(latest_query.split()) > 18 else "gpt-5-mini"
    #    model_name = chosen
    #else:
    #    model_name = model_name_req

    if model_name not in MODEL_MAP:
        raise HTTPException(status_code=400, detail=f"Unknown model '{model_name}'")
    full_url, api_key = MODEL_MAP[model_name]
    if not full_url or not api_key:
        raise HTTPException(status_code=500, detail=f"Backend for '{model_name}' not configured.")
    
    #print("Text gen: body.stream", body.stream)
    # -------- Streaming (SSE) for text models: proxy upstream
    if body.stream:
        stream_url = full_url if _endpoint_kind(full_url) == "chat" else (_switch_endpoint(full_url) or full_url)
        if "/responses" in stream_url:
            stream_url = stream_url.replace("/responses", "/chat/completions")
        
        #print(stream_url)
        #print(full_url)

        max_out = int(body.max_tokens) if body.max_tokens else MIN_OUTPUT_TOKENS
        if max_out < MIN_OUTPUT_TOKENS:
            max_out = MIN_OUTPUT_TOKENS

        headers_up = {
            "Accept": "text/event-stream",
            "Content-Type": "application/json",
            "Connection": "keep-alive",
            "api-key": api_key,
        }
        payload = {
            "messages": msgs,
            "stream": True,
            "response_format": {"type": "text"},
            "max_completion_tokens": max_out,
        }

        async def event_source():
            try:
                async with httpx.AsyncClient(timeout=None) as client:
                    async with client.stream("POST", stream_url, headers=headers_up, json=payload) as r:
                        #print(r)
                        if r.status_code >= 400:
                            text = await r.aread()
                            err = text.decode("utf-8", "ignore")
                            yield f"data: {json.dumps({'error': err})}\n\n".encode("utf-8")
                            yield b"data: [DONE]\n\n"
                            return
                        async for chunk in r.aiter_raw():
                            #print(chunk, end='')
                            if chunk:
                                yield chunk
            except Exception as e:
                #print(e)
                yield f"data: {json.dumps({'error': str(e)})}\n\n".encode("utf-8")
                yield b"data: [DONE]\n\n"
        
        #print("Attempting streaming response")
        return StreamingResponse(
            event_source(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )
    
    #print("Invoking second chance")
    # -------- Non-stream path (text)
    raw = await invoke_with_second_chance(full_url, api_key, msgs, body.temperature, body.top_p, body.max_tokens, model_name)
    text = _extract_text_from_response(raw).strip() or "[no_text]"

    out = {
        "id": raw.get("id", f"chatcmpl-{uuid.uuid4()}"),
        "object": raw.get("object", "chat.completion"),
        "created": raw.get("created", int(time.time())),
        "model": model_name,
        "choices": [{
            "index": 0,
            "message": {"role": "assistant", "content": text},
            "finish_reason": (raw.get("choices") or [{}])[0].get("finish_reason", raw.get("finish_reason", "stop"))
        }],
        "usage": raw.get("usage", {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0})
    }
    if body.debug:
        #print("Debug:", raw)
        out["raw_upstream"] = raw
    return JSONResponse(out)

# ----- Images: generation
@app.post("/v1/images/generations")
async def images_generate(body: ImageGenerationRequest):
    quality = (body.quality or "high").lower()
    if quality not in QUALITY_ENUM:
        raise HTTPException(status_code=400, detail=f"Invalid quality '{body.quality}'. Use one of {sorted(QUALITY_ENUM)}.")
    size = (body.size or AZ_IMG_SIZE)
    if size not in ALLOWED_EDIT_SIZE_STR and size != "1024x1024":
        size = "1024x1024"
    img = await call_azure_image_generation(
        prompt=body.prompt,
        size=size,
        n=body.n or 1,
        response_format=body.response_format or "url",
        quality=quality,
    )
    return JSONResponse(img)

# ----- Images: edits (JSON mode)
@app.post("/v1/images/edits:json")
async def images_edits_json(body: ImageEditJSON, request: Request):
    quality = (body.quality or "high").lower()
    if quality not in QUALITY_ENUM:
        raise HTTPException(status_code=400, detail=f"Invalid quality '{body.quality}'. Use one of {sorted(QUALITY_ENUM)}.")

    requested_size = body.size
    if requested_size and requested_size not in ALLOWED_EDIT_SIZE_STR:
        raise HTTPException(status_code=400, detail=f"Invalid size '{requested_size}'. Allowed: {sorted(ALLOWED_EDIT_SIZE_STR)}.")

    # Collect sources & masks
    sources: List[str] = []
    masks: List[Optional[str]] = []

    if body.image_url or body.image_b64:
        sources.append(body.image_url or body.image_b64)
        masks.append(body.mask_url or body.mask_b64)
    if body.images_url:
        for s in body.images_url: sources.append(s)
        if body.masks_url:
            for m in body.masks_url: masks.append(m)
        else:
            masks.extend([None] * len(body.images_url))
    if body.images_b64:
        for s in body.images_b64: sources.append(s)
        if body.masks_b64:
            for m in body.masks_b64: masks.append(m)
        else:
            masks.extend([None] * len(body.images_b64))

    if not sources:
        raise HTTPException(status_code=400, detail="Provide at least one image (url or base64).")

    # Prefer UI origin when absolutizing
    sources = [_absolutize_or_unwrap(s, request) for s in sources]
    if masks:
        masks = [(_absolutize_or_unwrap(m, request) if m else None) for m in masks]

    # Normalize images
    norm_images: List[Tuple[bytes, str, str, Tuple[int, int]]] = []
    for i, s in enumerate(sources):
        raw, _ = await _any_image_source_to_bytes(s)
        png_bytes, mime, (w, h) = _normalize_png_exact(raw, requested_size)
        norm_images.append((png_bytes, mime, f"image_{i}.png", (w, h)))

    # Normalize masks if provided
    norm_masks: List[Optional[Tuple[bytes, str, str]]] = []
    for i, m in enumerate(masks):
        if not m:
            norm_masks.append(None); continue
        raw_m, _ = await _any_image_source_to_bytes(m)
        expect_size = norm_images[min(i, len(norm_images)-1)][3]
        mask_png_bytes, mask_ct = _validate_mask_png(raw_m, expect_size)
        norm_masks.append((mask_png_bytes, mask_ct, f"mask_{i}.png"))

    composite = bool(body.composite) and len(norm_images) > 1
    primary_index = int(body.primary_index or 0)

    if composite:
        if primary_index < 0 or primary_index >= len(norm_images):
            primary_index = 0
        primary = norm_images[primary_index]
        refs = [ (b, m, n) for idx, (b, m, n, _sz) in enumerate(norm_images) if idx != primary_index ]
        size_str = f"{primary[3][0]}x{primary[3][1]}"
        mask_tuple = norm_masks[min(primary_index, len(norm_masks)-1)] if norm_masks else None
        #if mask_tuple is None:
        #    mask_tuple = _make_full_transparent_mask(primary[3][0], primary[3][1])
        res = await call_azure_image_edit_multipart(
            prompt=body.prompt,
            size=size_str,
            n=body.n or 1,
            primary_image=(primary[0], primary[1], primary[2]),
            mask_png=mask_tuple,
            reference_images=refs,
            response_format=body.response_format or "url",
            quality=quality,
        )
        return JSONResponse(res)

    if len(norm_images) == 1:
        b, m, n, (w, h) = norm_images[0]
        mask_tuple = norm_masks[0] if norm_masks else None
        #if mask_tuple is None:
        #    mask_tuple = _make_full_transparent_mask(w, h)
        res = await call_azure_image_edit_multipart(
            prompt=body.prompt, size=f"{w}x{h}", n=body.n or 1,
            primary_image=(b, m, n), mask_png=mask_tuple, reference_images=None,
            response_format=body.response_format or "url", quality=quality
        )
        return JSONResponse(res)

    # Batch
    batch_out = {"data": []}
    for i, (b, m, n, (w, h)) in enumerate(norm_images):
        mask_tuple = norm_masks[i] if (i < len(norm_masks)) else None
        #if mask_tuple is None:
        #    mask_tuple = _make_full_transparent_mask(w, h)
        res = await call_azure_image_edit_multipart(
            prompt=body.prompt, size=f"{w}x{h}", n=body.n or 1,
            primary_image=(b, m, n), mask_png=mask_tuple, reference_images=None,
            response_format=body.response_format or "url", quality=quality
        )
        if isinstance(res.get("data"), list) and res["data"]:
            batch_out["data"].append(res["data"][0])
    return JSONResponse(batch_out)

# ----- Images: edits (multipart)
@app.post("/v1/images/edits")
async def images_edits_form(
    prompt: str = Form(...),
    image: List[UploadFile] = File(..., description="One or more images; first is primary for composite"),
    mask: Optional[List[UploadFile]] = File(default=None),
    n: int = Form(1),
    size: Optional[str] = Form(None),
    response_format: str = Form("url"),
    composite: bool = Form(False),
    primary_index: int = Form(0),
    quality: str = Form("high"),
):
    quality_l = (quality or "high").lower()
    if quality_l not in QUALITY_ENUM:
        raise HTTPException(status_code=400, detail=f"Invalid quality '{quality}'. Use one of {sorted(QUALITY_ENUM)}.")

    req_size = size
    if req_size and req_size not in ALLOWED_EDIT_SIZE_STR:
        raise HTTPException(status_code=400, detail=f"Invalid size '{req_size}'. Allowed: {sorted(ALLOWED_EDIT_SIZE_STR)}.")

    if not image or len(image) == 0:
        raise HTTPException(status_code=400, detail="Provide at least one image file.")

    norm_images: List[Tuple[bytes, str, str, Tuple[int, int]]] = []
    for idx, up in enumerate(image):
        data = await up.read()
        if len(data) > MAX_IMAGE_BYTES:
            raise HTTPException(status_code=413, detail=f"Image '{up.filename}' exceeds 50 MB limit.")
        png_bytes, mime, (w, h) = _normalize_png_exact(data, req_size)
        norm_images.append((png_bytes, mime, up.filename or f"image_{idx}.png", (w, h)))

    norm_masks: List[Optional[Tuple[bytes, str, str]]] = []
    if mask:
        for i, mk in enumerate(mask):
            if mk is None:
                norm_masks.append(None); continue
            mdata = await mk.read()
            if len(mdata) > MAX_IMAGE_BYTES:
                raise HTTPException(status_code=413, detail=f"Mask '{mk.filename}' exceeds 50 MB limit.")
            expect_size = norm_images[min(i, len(norm_images)-1)][3]
            mask_png_bytes, mask_ct = _validate_mask_png(mdata, expect_size)
            norm_masks.append((mask_png_bytes, mask_ct, mk.filename or f"mask_{i}.png"))

    if composite and len(norm_images) > 1:
        if primary_index < 0 or primary_index >= len(norm_images):
            primary_index = 0
        primary = norm_images[primary_index]
        refs = [ (b, m, n) for idx, (b, m, n, _sz) in enumerate(norm_images) if idx != primary_index ]
        size_str = f"{primary[3][0]}x{primary[3][1]}"
        mask_tuple = norm_masks[min(primary_index, len(norm_masks)-1)] if norm_masks else None
        #if mask_tuple is None:
        #    mask_tuple = _make_full_transparent_mask(primary[3][0], primary[3][1])
        res = await call_azure_image_edit_multipart(
            prompt=prompt, size=size_str, n=n,
            primary_image=(primary[0], primary[1], primary[2]),
            mask_png=mask_tuple, reference_images=refs,
            response_format=response_format, quality=quality_l
        )
        return JSONResponse(res)

    if len(norm_images) == 1:
        b, m, name, (w, h) = norm_images[0]
        mask_tuple = norm_masks[0] if norm_masks else None
        #if mask_tuple is None:
        #    mask_tuple = _make_full_transparent_mask(w, h)
        res = await call_azure_image_edit_multipart(
            prompt=prompt, size=f"{w}x{h}", n=n,
            primary_image=(b, m, name), mask_png=mask_tuple,
            reference_images=None, response_format=response_format, quality=quality_l
        )
        return JSONResponse(res)

    # Batch
    batch_out = {"data": []}
    for i, (b, m, name, (w, h)) in enumerate(norm_images):
        mask_tuple = norm_masks[i] if (i < len(norm_masks)) else None
        #if mask_tuple is None:
        #    mask_tuple = _make_full_transparent_mask(w, h)
        res = await call_azure_image_edit_multipart(
            prompt=prompt, size=f"{w}x{h}", n=1,
            primary_image=(b, m, name), mask_png=mask_tuple,
            reference_images=None, response_format=response_format, quality=quality_l
        )
        if isinstance(res.get("data"), list) and res["data"]:
            batch_out["data"].append(res["data"][0])
    return JSONResponse(batch_out)

# -----------------------------
# Local run
# -----------------------------
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)