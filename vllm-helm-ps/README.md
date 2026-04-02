# vLLM Helm post-install snippets (`vllm-helm-ps`)

Small **Kubernetes manifests** and notes used **alongside** the main chart in [`../vllm-helm-charts/`](../vllm-helm-charts/README.md)—for example after installing the vLLM stack from Helm, or when tuning **GKE**-specific resources (PVC, HPA, model ConfigMap).

This folder is **not** a full Helm chart; apply YAML selectively.

---

## Directory layout

```
vllm-helm-ps/
├── README.md          # This file (replaces/supersedes install.md narrative)
├── install.md         # Short Helm one-liner reference (kept for backward links)
├── pvc.yaml           # Additional or environment-specific PVC
├── hpa.yaml           # Example HorizontalPodAutoscaler
└── model-config.yaml  # Model / ConfigMap values for `helm upgrade --install`
```

---

## What each file does

| File | Role |
|------|------|
| `install.md` | Minimal command snippet: `helm repo add`, `helm upgrade --install` with `-f model-config.yaml`, namespace `project-dev`. Use as a quick copy-paste; details below expand on it. |
| `pvc.yaml` | Declares extra **PersistentVolumeClaim** (storage class, size, access modes) for model weights or cache volumes not covered by the chart defaults. |
| `hpa.yaml` | Example **HPA** targeting router or worker Deployments—adjust `apiVersion`, metrics, and scale targets to match your metrics server and workload names. |
| `model-config.yaml` | Values file (or fragment) passed to **`helm upgrade -f`** to pin model image, GPU resources, or chart values for the vLLM production stack. |

---

## Typical flow

1. Install or upgrade the stack from **`vllm-helm-charts`** (see that README).
2. Apply **`pvc.yaml`** if you need an extra volume; create matching PV/StorageClass in GKE if required.
3. Apply **`hpa.yaml`** after Deployments exist and metrics are available.
4. Keep **`model-config.yaml`** in version control as the source of truth for image tags and model-related Helm values.

### Helm one-liner (from `install.md`)

```shell
helm repo add vllm https://vllm-project.github.io/production-stack
helm upgrade --install vllm vllm/vllm-stack -f model-config.yaml \
  --namespace project-dev --create-namespace --debug
```

Adjust repo URL, release name, and namespace to match your environment.

---

## Related

- Main chart and values reference: [`../vllm-helm-charts/README.md`](../vllm-helm-charts/README.md)
