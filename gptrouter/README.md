# GPT Router (`gptrouter`)

FastAPI application that **proxies** requests to **Azure OpenAI** deployments (GPT‑5 family “Responses” API URLs, image generation/editing). It exposes an **OpenAI-like** surface so clients can call familiar paths such as `/v1/chat/completions` and `/v1/images/*` while traffic goes to your Azure endpoints.

This is **not** the same as `gemini_router/`, which uses **Google Gemini**.

**Default port:** depends on `uvicorn` invocation; configure via app/env (commonly `8000`).

---

## Directory layout

```
gptrouter/
├── main.py           # Entire application: config, Azure URLs/keys, model map, image helpers, all routes
└── requirements.txt  # fastapi, uvicorn, httpx, Pillow, pydantic, etc.
```

---

## What each file does

| File | Role |
|------|------|
| `main.py` | **Single module app.** Loads configuration from environment (with optional `.env` via `python-dotenv`). Defines Azure endpoint URLs and API keys for GPT‑5 / mini / nano and image deployments; `MODEL_MAP` routing; image size/quality rules; FastAPI routes: `GET /`, `GET /healthz`, `GET /v1/models`, `POST /v1/chat/completions`, image generation and edits (JSON and multipart). Uses `httpx` for upstream calls and optional Pillow for image normalization. |
| `requirements.txt` | Declares Python dependencies for local install and deployment. |

---

## Configuration

- **Secrets:** set `AZ_GPT5_KEY`, `AZ_GPT5MINI_KEY`, `AZ_NANO_KEY`, and `AZ_IMG_KEY` via environment variables or a local `.env` file (see `.env.example`). They are **not** stored in the repository.
- **URLs:** optional defaults for non-secret endpoint URLs live in `DEFAULTS` in `main.py`; override with `AZ_GPT5_URL`, `AZ_GPT5MINI_URL`, `AZ_NANO_URL`, `AZ_IMG_*` as needed.
- If a key was ever pushed to GitHub, **rotate it in Azure** and use the new value only in `.env` or your secret store.

Example local run:

```bash
cd gptrouter
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export AZ_GPT5_URL=... AZ_GPT5_KEY=...   # plus other vars your deployment needs
uvicorn main:app --host 0.0.0.0 --port 8000
```

---

## Smoke test

```bash
cd gptrouter
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # fill keys before running
uvicorn main:app --host 0.0.0.0 --port 8000
# in another terminal
curl -s http://127.0.0.1:8000/healthz
```

Expected response includes `{"ok": true}`.

---

## API overview

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/` | Service status JSON (`service`, `version`, `min_output_tokens`) |
| GET | `/healthz` | Health check for probes |
| GET | `/v1/models` | Lists models exposed by this router |
| POST | `/v1/chat/completions` | Chat completions proxied to Azure |
| POST | `/v1/images/generations` | Image generation |
| POST | `/v1/images/edits` / `edits:json` | Image editing |

Exact behavior and payloads follow OpenAI-compatible conventions where applicable, with Azure-specific adjustments inside `main.py`.

---

## Relationship to other Project components

| Component | Backend |
|-----------|---------|
| This folder | Azure OpenAI |
| `gemini_router/` | Google Gemini |
| `mcp-server/` | BigQuery (TV KPIs), unrelated HTTP API |
