# Priority PayGo POC (Vertex AI)

This proof-of-concept compares **Standard PayGo** vs **Priority PayGo** for **Vertex AI** Gemini REST calls, using request headers and an **async load generator**. Output is CSV plus a console summary (latency, 429 rate, `trafficType`).

---

## Directory layout

```
priority-paygo-poc/
├── README.md           # This file
├── requirements.txt    # Python dependencies for the experiment
├── vertex_call.py      # Vertex AI HTTP client: standard vs priority header modes
├── load_test.py        # Async load generator driving many requests
└── run_experiment.sh   # Shell wrapper: sets env, runs the experiment, writes CSVs
```

---

## What each file does

| File | Role |
|------|------|
| `vertex_call.py` | Implements calls to the Vertex Gemini endpoint with configurable **mode** (`none`, `priority_spill`, `priority_only`) to set `X-Vertex-AI-*` headers; records status, latency, and response metadata (including `usageMetadata.trafficType` when present). |
| `load_test.py` | Concurrent/async request loop (rates, concurrency, duration) that invokes the vertex client and aggregates statistics for export. |
| `run_experiment.sh` | Entry script: exports `PROJECT_ID`, `MODEL_ID`, runs Python, produces `standard.csv` and `priority.csv` (or equivalent names per script), prints summary. |
| `requirements.txt` | Pins libraries (e.g. `httpx`/`aiohttp`, `google-auth`, etc.—see file for exact list). |

---

## Prerequisites

- Python 3.9+
- `gcloud` installed and authenticated
- Application Default Credentials:

  ```bash
  gcloud auth application-default login
  ```

---

## Run

```bash
export PROJECT_ID="YOUR_GCP_PROJECT"
export MODEL_ID="gemini-2.5-flash"   # must be valid for Vertex global endpoint

bash run_experiment.sh
```

Adjust variables inside `run_experiment.sh` or `vertex_call.py` if your team uses different regions or endpoints.

---

## Output

- **`standard.csv`** — Standard PayGo (no priority headers).
- **`priority.csv`** — Priority PayGo (priority-related headers).

Console summary typically includes:

- Total requests, 429 count/percentage
- Latency p50 / p95
- Distribution of `trafficType` from `usageMetadata.trafficType`

---

## Modes (conceptual)

| Mode | Meaning |
|------|---------|
| `none` | Standard PayGo |
| `priority_spill` | Header `X-Vertex-AI-LLM-Shared-Request-Type=priority` |
| `priority_only` | Headers `X-Vertex-AI-LLM-Request-Type=shared` and `X-Vertex-AI-LLM-Shared-Request-Type=priority` |

Exact header sets are implemented in `vertex_call.py`—verify against current Vertex documentation.
