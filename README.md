# Project

Monorepo for LLM routing (Gemini, Azure OpenAI), TV viewership tools (BigQuery), inference on Kubernetes (vLLM, Ollama), and supporting scripts. **There is no single install** for the whole tree—each component has its own `requirements.txt` or Helm chart.

**Per-folder documentation:** every top-level project directory listed below includes a **`README.md`** with a **directory tree** and **what each file does** (except root-only assets, which are described under [Root repository files](#root-repository-files)).

---

## Quick map

| Directory | Role |
|-----------|------|
| [`gemini_router/`](#gemini_router) | Google Gemini router (OpenAI-compatible API) + artifact generation |
| [`gptrouter/`](#gptrouter) | Azure OpenAI GPT‑5 / image proxy (OpenAI-compatible API) |
| [`mcp-server/`](#mcp-server) | TV viewership KPIs via BigQuery (standalone FastAPI) |
| [`mcp-server-helm/`](#mcp-server-helm) | Helm chart for `mcp-server` |
| [`ollama-helm/`](#ollama-helm) | Community-style Helm chart for Ollama on Kubernetes |
| [`vllm-helm-charts/`](#vllm-helm-charts) | Helm chart for vLLM stack (router, workers, Ray, LoRA, cache) |
| [`vllm-helm-ps/`](#vllm-helm-ps) | Extra manifests/snippets for vLLM on GKE (PVC, HPA, model config) |
| [`priority-paygo-poc/`](#priority-paygo-poc) | Vertex AI priority / pay-as-you-go experiment |
| [`scripts/`](#scripts) | One-off DB/API utilities |
| [`filestore/`](#filestore) | GKE Filestore PV/PVC-style YAML for shared storage |

---

## Root repository files

| File | Purpose |
|------|---------|
| `README.md` | This document |
| `.gitignore` | Ignores `venv`, `__pycache__`, `.env`, IDE files, etc. |
| `TestGPU.md` | Steps to run the CUDA vector-add sample pod and read logs |
| `cuda-vectoradd.yaml` | Kubernetes Job manifest: NVIDIA CUDA sample to verify GPU after GPU Operator |
| `gpu-operator-setup.md` | Notes for installing/configuring the NVIDIA GPU Operator |
| `gpu-operator-quota.yaml` | Example `ResourceQuota` for GPU workloads |

---

## `gemini_router/`

FastAPI service that exposes an **OpenAI-compatible** surface (e.g. `/v1/chat/completions`) backed by **Google Gemini** (`google.genai`), plus optional **artifact** endpoints (documents, charts, exports). Kubernetes manifests deploy it as `gemini-router`.

| File / path | Purpose |
|-------------|---------|
| `main.py` | App entry: routing, model selection, streaming, Gemini calls, integration with artifact pipeline |
| `requirements.txt` | Python dependencies for the service |
| `dockerfile` | Container image build (uvicorn) |
| `.env` | Local env vars (not committed if gitignored); API keys, feature flags |
| `deployment.yaml` | Kubernetes `Deployment` (container image, resources, labels) |
| `service.yaml` | Kubernetes `Service` (ClusterIP, port 8001) |
| `artifact/__init__.py` | Package marker |
| `artifact/routes.py` | FastAPI routes for artifact-related HTTP API |
| `artifact/schemas.py` | Pydantic / request-response schemas |
| `artifact/service.py` | Orchestrates artifact generation |
| `artifact/spec_builder.py` | Builds specs for multi-format outputs |
| `artifact/utils.py` | Shared helpers |
| `artifact/storage_local.py` | Local filesystem storage for artifacts |
| `artifact/storage_gcs.py` | Google Cloud Storage for artifacts |
| `artifact/generators/__init__.py` | Package marker |
| `artifact/generators/docx_gen.py` | Word (DOCX) generation |
| `artifact/generators/pdf_gen.py` | PDF generation |
| `artifact/generators/pptx_gen.py` | PowerPoint generation |
| `artifact/generators/xlsx_gen.py` | Excel generation |
| `artifact/generators/png_gen.py` | PNG image output |
| `artifact/generators/png_chart_gen.py` | Chart images as PNG |

**Kubernetes migration:** If you previously deployed resources named `gemini-3-prod`, remove them before applying the current `deployment.yaml` / `service.yaml` (resources are named `gemini-router`). Adjust the container `image` in `deployment.yaml` to match your registry.

---

## `gptrouter/`

Standalone FastAPI app that **proxies** to **Azure OpenAI** (GPT‑5 family “Responses” URLs, image generation/editing). Exposes OpenAI-like paths (`/v1/chat/completions`, `/v1/images/generations`, edits). **Not** the same backend as `gemini_router` (Azure vs Google).

| File | Purpose |
|------|---------|
| `main.py` | Full router: models, image handling, Azure HTTP client, CORS, routes |
| `requirements.txt` | FastAPI, uvicorn, httpx, Pillow, etc. |

Configure endpoints and secrets via **environment variables** (avoid committing API keys in code).

---

## `mcp-server/`

**Standalone** FastAPI service: TV **viewership** KPIs from **BigQuery** stored procedures. **Does not import** `gemini_router` or `gptrouter`. Suitable to copy into its own Git repository.

| File | Purpose |
|------|---------|
| `main.py` | FastAPI app, `/health`, includes API router |
| `routes.py` | POST endpoints for genre-wise KPIs, available genres, target regions |
| `bq_service.py` | BigQuery client; calls stored procedures from `config.py` |
| `config.py` | Fully qualified BigQuery procedure names (project/dataset) |
| `settings.py` | `GOOGLE_APPLICATION_CREDENTIALS` path and project id |
| `request_models.py` | Pydantic request bodies |
| `response_models.py` | Pydantic responses |
| `genre_data.py` | Static / sample genre-related data if used |
| `testing.py` | Manual script-style test of BigQuery stored procedure (dev use) |
| `requirements.txt` | Python dependencies |
| `Dockerfile` | Production-style image (non-root user, uvicorn on port 8000) |
| `compose.yaml` | `docker compose` service mapping port 8000 |
| `.dockerignore` | Excludes README, venv, compose from build context |
| `README.md` | Runbook: Open WebUI, Docker, GCP build/push, Helm deploy |

Place a service account JSON where `settings.py` expects it, or override env vars.

---

## `mcp-server-helm/`

Minimal Helm chart wrapping the MCP server Deployment/Service for Kubernetes.

| File | Purpose |
|------|---------|
| `chart.yaml` | Chart metadata (`name: mcp-server`, version) |
| `values.yaml` | Image repository, tag, service ports, replica settings |
| `templates/deployment.yaml` | Kubernetes Deployment template |
| `templates/service.yaml` | Kubernetes Service template |

---

## `ollama-helm/`

Upstream-oriented **Helm chart** to run **Ollama** on Kubernetes (Deployment, PVC, optional ingress, HPA, Knative, etc.). Includes CI/CD and community files from the chart’s origin.

| File / path | Purpose |
|-------------|---------|
| `Chart.yaml` | Chart name, version, dependencies |
| `values.yaml` | Default values (image, resources, persistence, ingress) |
| `README.md` | Install and configuration documentation |
| `LICENSE` | License text |
| `artifacthub-repo.yml` | Artifact Hub listing metadata |
| `banner.png` | Chart / docs asset |
| `kind-config.yml` | Local KinD cluster config for testing |
| `ci/test-values.yaml` | Values used in CI |
| `.helmignore` | Files excluded from chart package |
| `.drone.yml` | Drone CI (if used) |
| `.github/workflows/ci.yaml`, `cd.yaml` | GitHub Actions |
| `.github/ISSUE_TEMPLATE/*`, `pull_request_template.md`, `FUNDING.yaml` | GitHub templates |
| `templates/_helpers.tpl` | Helm named templates |
| `templates/deployment.yaml` | Ollama Deployment |
| `templates/service.yaml` | Service |
| `templates/serviceaccount.yaml` | ServiceAccount |
| `templates/pvc.yaml` | PersistentVolumeClaim for models |
| `templates/ingress.yaml` | Ingress |
| `templates/hpa.yaml` | HorizontalPodAutoscaler |
| `templates/knative/service.yaml` | Optional Knative Service |
| `templates/resourceclaimtemplate.yaml` | DRA resource claims (if enabled) |
| `templates/virtualService.yaml` | Istio VirtualService (if used) |
| `templates/extra-manifests.yaml` | Hook for extra YAML |
| `templates/tests/test-connection.yaml` | Helm test pod |
| `templates/NOTES.txt` | Post-install notes |

---

## `vllm-helm-charts/`

Helm chart **`vllm-stack`**: production-style layout for **vLLM** with router, multi-GPU vLLM deployments, **Ray** cluster, **LoRA** controller/adapters, cache server, ingress, PDB, roles, optional OpenShift `Route`, shared storage, and a **CRD** for LoRA adapters.

| File | Purpose |
|------|---------|
| `Chart.yaml` | Chart version (e.g. 0.1.7), description |
| `values.yaml` | Primary configuration |
| `values-example.yaml` | Example overrides |
| `values.schema.json` | Values validation schema |
| `README.md` | Chart documentation |
| `test.sh` | Helper script to test chart rendering or install |
| `ct.yaml`, `lintconf.yaml` | Chart testing / lint config |
| `.helmignore` | Packaged chart exclusions |
| `crds/crd-lora-adapter.yaml` | CustomResourceDefinition for LoRA adapters |
| `templates/_helpers.tpl` | Helm helpers |
| `templates/configmap.yaml` | ConfigMaps |
| `templates/secrets.yaml` | Secrets template |
| `templates/serviceaccount.yaml` | ServiceAccount |
| `templates/role.yaml`, `rolebinding.yaml` | RBAC |
| `templates/pvc.yaml` | Persistent volumes / claims |
| `templates/shared-storage.yaml` | Shared storage resources |
| `templates/deployment-router.yaml` | Request router Deployment |
| `templates/deployment-vllm-multi.yaml` | vLLM worker Deployment(s) |
| `templates/deployment-cache-server.yaml` | Cache server |
| `templates/deployment-lora-controller.yaml` | LoRA controller |
| `templates/deployment-lora-adapter.yaml` | LoRA adapter workloads |
| `templates/service-router.yaml`, `service-vllm.yaml`, `service-cache-server.yaml` | Services |
| `templates/ray-cluster.yaml` | Ray cluster resource |
| `templates/ingress.yaml` | Ingress |
| `templates/hpa-router.yaml` | HPA for router |
| `templates/poddisruptionbudget.yaml` | PDB |
| `templates/route.yaml` | OpenShift Route (optional) |

---

## `vllm-helm-ps/`

**Post-install / platform-specific** snippets for vLLM on GKE (not a full chart). Use with or after `vllm-helm-charts`.

| File | Purpose |
|------|---------|
| `install.md` | Install notes and context |
| `pvc.yaml` | Additional or example PVC |
| `hpa.yaml` | Example HPA |
| `model-config.yaml` | Model-related ConfigMap or parameters |

---

## `priority-paygo-poc/`

Proof-of-concept for **Vertex AI** priority / pay-as-you-go style experiments (calls, load testing).

| File | Purpose |
|------|---------|
| `README.md` | Experiment description |
| `vertex_call.py` | Vertex API usage |
| `load_test.py` | Load testing script |
| `run_experiment.sh` | Shell driver for runs |
| `requirements.txt` | Python dependencies |

---

## `scripts/`

Ad-hoc scripts (expect local DB/API configuration; not wired into other packages).

| File | Purpose |
|------|---------|
| `prompt_update.py` | OAuth token fetch + Postgres `user` table reads / prompt-related updates (placeholders for URLs and credentials) |
| `chat_background_image_update.py` | Postgres access to `user` table and related image/background update logic |

---

## `filestore/`

Google **Filestore** (CSI) **PersistentVolume** manifests for GKE—shared ReadWriteMany storage (e.g. model or data volumes).

| File | Purpose |
|------|---------|
| `filestore-project.yaml` | PV tied to a Project Filestore instance (example IP/volume handle) |
| `filestore-test.yaml` | Test environment PV |
| `filestore-test-deployment.yaml` | Deployment (or related workload) using test filestore |

Review IPs and `volumeHandle` values before applying in a new cluster.

---

## mcp-server: not coupled to the rest of Project

The `mcp-server/` app does **not** import `gemini_router/`, `gptrouter/`, or other folders. To **split into a new repository**:

1. Copy **`mcp-server/`** (and optionally **`mcp-server-helm/`**).
2. Add a short root `README` pointing to `mcp-server/README.md`.
3. Supply GCP credentials per `settings.py` / env.

---

## Quick smoke checks

Use these to verify the three API services start successfully:

```bash
# gptrouter
cd gptrouter && python -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt && uvicorn main:app --host 0.0.0.0 --port 8000
# check: curl -s http://127.0.0.1:8000/healthz

# mcp-server
cd mcp-server && python -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt && uvicorn main:app --host 0.0.0.0 --port 8000
# check: curl -s http://127.0.0.1:8000/health

# gemini_router
cd gemini_router && python -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt && uvicorn main:app --host 0.0.0.0 --port 8001
# check: curl -s http://127.0.0.1:8001/health || curl -s http://127.0.0.1:8001/
```

---

## Getting started

1. Open the component directory you need.
2. Read its `README.md` (if any) and `requirements.txt` or Helm `values.yaml`.
3. Run locally (`uvicorn`, `pip install -r requirements.txt`), build Docker from that folder’s Dockerfile, or `helm install` from the chart directory.

**Secrets:** Use `.env` or Kubernetes secrets; do not commit API keys. Root `.gitignore` includes `.env`.
