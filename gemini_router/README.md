# Gemini Router

FastAPI service that exposes an **OpenAI-compatible** HTTP API (for example `POST /v1/chat/completions`) backed by **Google Gemini** (`google.genai`). It also serves **artifact** endpoints that generate office documents, PDFs, PNGs, and charts via the `artifact/` package. Optional routing can delegate to other OpenAI-compatible backends via environment variables.

**Port:** `8001` in Docker/Kubernetes examples in this folder (see `dockerfile` and `service.yaml`).

---

## Directory layout

```
gemini_router/
├── main.py                 # Application entry: Gemini client, chat routes, streaming, pipes, artifact wiring
├── requirements.txt        # Python dependencies (FastAPI, google-genai, etc.)
├── dockerfile              # Container image (uvicorn)
├── .env                    # Local environment (gitignored when using root .gitignore); API keys and flags
├── deployment.yaml         # Kubernetes Deployment (container image, resources, labels)
├── service.yaml            # Kubernetes Service (ClusterIP → port 8001)
└── artifact/               # Sub-app: structured file generation + GCS/local storage
    ├── __init__.py
    ├── routes.py           # FastAPI routes for artifact HTTP API
    ├── schemas.py          # Pydantic models for requests/responses
    ├── service.py          # Orchestrates generation pipeline
    ├── spec_builder.py     # Builds output specifications from user/tool input
    ├── utils.py            # Shared helpers
    ├── storage_local.py    # Persists artifacts on local disk
    ├── storage_gcs.py      # Persists artifacts in Google Cloud Storage
    └── generators/
        ├── __init__.py
        ├── docx_gen.py     # Microsoft Word output
        ├── pdf_gen.py      # PDF output
        ├── pptx_gen.py     # PowerPoint output
        ├── xlsx_gen.py     # Excel output
        ├── png_gen.py      # Raster images
        └── png_chart_gen.py # Chart images as PNG
```

---

## What each file does

| File | Role |
|------|------|
| `main.py` | Defines the FastAPI app, health and model listing, OpenAI-style chat completion handler, Gemini request/response mapping, streaming (SSE), optional “pipe” agents (e.g. viewership/revenue), and integration hooks for artifacts. |
| `requirements.txt` | Pins or ranges Python packages required to run the server. |
| `dockerfile` | Multi-stage–style slim Python image; installs deps and runs `uvicorn` on port 8001. |
| `.env` | Local-only variables (e.g. `GOOGLE_API_KEY`, `MODEL_DECIDER`, feature toggles). Do not commit secrets. |
| `deployment.yaml` | Runs the router as a Kubernetes `Deployment` (name `gemini-router`, selector `app: gemini-router`). Update `image:` to your registry. |
| `service.yaml` | Exposes the deployment inside the cluster on port 8001. |

### `artifact/` package

| File | Role |
|------|------|
| `routes.py` | HTTP endpoints that trigger artifact generation and return metadata or download links. |
| `schemas.py` | Validates input/output shapes for artifact APIs. |
| `service.py` | Coordinates spec building, generator dispatch, and storage. |
| `spec_builder.py` | Turns user or LLM tool output into a concrete generation spec (format, fields, chart options). |
| `utils.py` | Cross-cutting helpers (formatting, validation, errors). |
| `storage_local.py` | Writes files under a configurable local path. |
| `storage_gcs.py` | Uploads objects to GCS buckets with predictable keys/prefixes. |
| `generators/*.py` | One module per output type; each knows how to render that format from the spec. |

---

## Run locally

```bash
cd gemini_router
python -m venv .venv && source .venv/bin/activate   # or your preferred env manager
pip install -r requirements.txt
# Set GOOGLE_API_KEY / GOOGLE_GENAI_* per google-genai docs
uvicorn main:app --host 0.0.0.0 --port 8001
```

## Smoke test

```bash
cd gemini_router
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
# set GOOGLE_API_KEY / GOOGLE_GENAI_*
uvicorn main:app --host 0.0.0.0 --port 8001
# in another terminal
curl -s http://127.0.0.1:8001/health || curl -s http://127.0.0.1:8001/
```

Use whichever route is enabled in your current `main.py` build (`/health` or `/`).

---

## Docker

```bash
docker build -f dockerfile -t gemini-router:local .
docker run --rm -p 8001:8001 --env-file .env gemini-router:local
```

## Kubernetes

Apply `deployment.yaml` and `service.yaml` to your namespace after aligning the container image with your registry. If you previously used resources named `gemini-3-prod`, delete them first to avoid conflicts with `gemini-router`.

---

## Relationship to other Project components

- **`gptrouter/`** targets **Azure OpenAI**, not Gemini—different service.
- **`mcp-server/`** is a separate BigQuery TV viewership API; it does not import this package.
