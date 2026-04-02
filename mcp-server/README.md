# TV Viewership MCP Server

A **FastAPI** service that exposes TV **viewership KPIs** (GRP, TRP, reach, etc.) by calling **BigQuery stored procedures** in your GCP project. It is intended to be used as a **tool backend** (e.g. from Open WebUI or other MCP-compatible clients) and is **standalone**: it does not import `gemini_router/`, `gptrouter/`, or other Project packages.

**Listen port:** `8000` (Dockerfile / compose).

---

## Directory layout

```
mcp-server/
├── main.py              # FastAPI app factory, CORS, mounts `routes`, `/health`
├── routes.py            # POST endpoints for viewership and lookup APIs
├── bq_service.py        # BigQuery client; executes stored procedures from config
├── config.py            # Fully qualified procedure names (project.dataset.sp_*)
├── settings.py          # BQ project id and path to service account JSON
├── request_models.py    # Pydantic request bodies
├── response_models.py   # Pydantic response models
├── genre_data.py        # Supplemental/static genre-related data if used by routes
├── testing.py           # Standalone script to test a stored procedure (development)
├── requirements.txt     # Python dependencies
├── Dockerfile           # Production-oriented image (non-root user, uvicorn :8000)
├── compose.yaml         # `docker compose` build + port 8000:8000
├── .dockerignore        # Excludes README, venv, compose from build context
└── README.md            # This file
```

---

## What each file does

| File | Role |
|------|------|
| `main.py` | Creates the FastAPI app (`title`: TV Viewership), adds permissive CORS, includes `routes.router`, exposes `GET /health` returning `{"status":"ok"}`. |
| `routes.py` | Defines POST routes such as genre-wise viewership and “available genres / target regions”; validates bodies with `request_models`; returns `response_models`; delegates to `bq_service`. |
| `bq_service.py` | Builds service-account credentials from `settings`, constructs `bigquery.Client`, runs `CALL` SQL for each stored procedure, maps rows to Pydantic responses, raises HTTP errors on failure. |
| `config.py` | Constants: full BigQuery routine IDs (`SP_GENRE_VIEWERSHIP`, `SP_AVAILABLE_GENRES`, `SP_AVAILABLE_TARGET_REGIONS`). |
| `settings.py` | Sets `BQ_PROJECT` and `GOOGLE_APPLICATION_CREDENTIALS` (default: `js-project-dslabs.json` beside this package) and exports the path into `os.environ` for Google client libraries. |
| `request_models.py` | Models for genre, year, week, target, region, channel/resolution lists, etc. |
| `response_models.py` | Models for tabular KPI results returned to clients. |
| `genre_data.py` | Optional helpers or sample data for genre resolution. |
| `testing.py` | Manual test harness that runs a hardcoded `CALL` query; useful for verifying credentials and network access to BigQuery. |
| `requirements.txt` | `fastapi`, `uvicorn`, `google-cloud-bigquery`, `pydantic`, etc. |
| `Dockerfile` | Installs deps from `requirements.txt`, copies source, runs as non-root `appuser`, CMD `uvicorn main:app --host 0.0.0.0 --port 8000`. |
| `compose.yaml` | Builds context `.`, publishes port 8000. |
| `.dockerignore` | Keeps image small and avoids copying secrets/README into the layer unnecessarily. |

---

## Prerequisites

- GCP project with BigQuery enabled and stored procedures deployed (names must match `config.py` or you change `config.py`).
- A **service account JSON** with BigQuery job permissions; path must match `settings.py` or override `GOOGLE_APPLICATION_CREDENTIALS`.

---

## Run with Docker Compose

From **this directory** (`mcp-server/`):

```bash
docker compose up --build
# Service: http://127.0.0.1:8000  — try GET /health
```

---

## Smoke test

```bash
cd mcp-server
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000
# in another terminal
curl -s http://127.0.0.1:8000/health
```

Expected response: `{"status":"ok"}`.

---

## Open WebUI (tools) quick path

1. Run Open WebUI (see official image docs).
2. Clone this repo (or a repo that contains only `mcp-server/`), `cd mcp-server`.
3. `docker compose up --build`.
4. In Open WebUI → Admin → Tools, add base URL `http://host.docker.internal:8000` (or your reachable URL).

---

## Deploy on GCP / Kubernetes (summary)

1. Build and push an image from `mcp-server/` (example tag in your org’s registry).
2. Update **`mcp-server-helm/`** (sibling folder) `values.yaml` or `templates/deployment.yaml` with that image.
3. `kubectl apply` or `helm upgrade` into the target namespace.

Example build/push (adjust registry and tag):

```bash
cd mcp-server
docker build --network=host -t YOUR_REGISTRY/mcp_server:dev-TAG .
docker push YOUR_REGISTRY/mcp_server:dev-TAG
```

If `kubectl` needs a proxy (jump host), follow your platform team’s tunnel and `HTTPS_PROXY` instructions.

---

## Standalone repository

Copy **only** `mcp-server/` (and optionally `mcp-server-helm/`) into a new Git repository. No import paths need to change. Add a root `README` that points here.
