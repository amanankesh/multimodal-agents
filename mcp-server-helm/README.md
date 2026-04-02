# MCP Server Helm chart

Minimal **Helm chart** to deploy the **mcp-server** FastAPI app (TV viewership / BigQuery) on Kubernetes. The chart lives next to `../mcp-server/` in the Project monorepo.

**Chart name:** `mcp-server` (see `chart.yaml`).

---

## Directory layout

```
mcp-server-helm/
├── chart.yaml                 # Chart apiVersion v2, name, version
├── values.yaml                # Default image repository, tag, service type/port, resources
├── README.md                  # This file
└── templates/
    ├── deployment.yaml        # Deployment: image, port 8000, readiness/liveness on /health
    └── service.yaml           # ClusterIP Service fronting the pods
```

---

## What each file does

| File | Role |
|------|------|
| `chart.yaml` | Declares Helm chart metadata (`name: mcp-server`, `version`, `type: application`). |
| `values.yaml` | Default `image.repository`, `image.tag`, `pullPolicy`, `service.type`, `service.port`, and optional `resources` map for the pod. |
| `templates/deployment.yaml` | Renders a `Deployment` (e.g. `mcpserver-deployment`), container port 8000, HTTP probes on `/health`, CPU/memory limits. **Image** is often set here explicitly in Project copies—align with your CI or switch to `values` templating. |
| `templates/service.yaml` | Renders a `Service` selecting the app labels and exposing the pod port. |

---

## Install

From this directory, with `kubectl` configured:

```bash
# Option A: template and apply (if templates are plain YAML in your copy)
helm template mcp-server . -f values.yaml | kubectl apply -f -

# Option B: if chart is fully templated with {{ .Values }}
helm upgrade --install mcp-server . -f values.yaml -n YOUR_NAMESPACE --create-namespace
```

Update **`values.yaml`** (or patch `templates/deployment.yaml`) so `image.repository` and `image.tag` match the image built from `../mcp-server/Dockerfile`.

---

## Related

- Application source and API details: [`../mcp-server/README.md`](../mcp-server/README.md)
