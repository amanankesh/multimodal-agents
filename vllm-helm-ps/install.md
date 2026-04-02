See **[README.md](./README.md)** for directory layout, what each file does, and the full Helm workflow.

Quick install (remote chart + local values):

```shell
helm repo add vllm https://vllm-project.github.io/production-stack
helm upgrade --install vllm vllm/vllm-stack -f model-config.yaml \
  --namespace project-dev --create-namespace --debug
```
