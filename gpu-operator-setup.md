Create Namespace

``kubectl create namespace gpu-operator``

Apply the ResourceQuota (allowing critical priority classes):

``kubectl apply -n gpu-operator -f gpu-operator-quota.yaml``

``kubectl get resourcequota -n gpu-operator``

nvidia-gpu-operator install

```shell
helm repo add nvidia https://helm.ngc.nvidia.com/nvidia \
  && helm repo update
```

```shell
helm install --wait --generate-name \
  -n gpu-operator \
  nvidia/gpu-operator \
  --set hostPaths.driverInstallDir=/home/kubernetes/bin/nvidia \
  --set toolkit.installDir=/home/kubernetes/bin/nvidia \
  --set cdi.enabled=true \
  --set cdi.default=true \
  --set driver.enabled=false
```

``kubectl get pods -n gpu-operator``


Reference link - https://cloud.google.com/kubernetes-engine/docs/how-to/gpu-operator