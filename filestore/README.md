# `filestore/`

Kubernetes **`PersistentVolume`** manifests for **Google Cloud Filestore** (NFS) accessed via the **GKE Filestore CSI driver**. Use these when workloads need **ReadWriteMany** shared storage (for example model caches or shared data across pods).

**Important:** IP addresses, `volumeHandle`, instance names, and regions in these files are **examples from a specific environment**. Edit them before applying to a new cluster.

---

## Directory layout

```
filestore/
├── filestore-project.yaml              # PV for “project” Filestore instance (example IP / handle)
├── filestore-test.yaml               # PV for a test Filestore instance
├── filestore-test-deployment.yaml    # Example workload using test storage (if applicable)
└── README.md                         # This file
```

---

## What each file does

| File | Role |
|------|------|
| `filestore-project.yaml` | Defines a `PersistentVolume` with `storageClassName` matching your Filestore StorageClass, `csi.driver: filestore.csi.storage.gke.io`, `volumeHandle` identifying the Filestore instance/region/share, and `capacity` / `accessModes: ReadWriteMany`. Binds to a named Filestore export (example IP under `volumeAttributes`). |
| `filestore-test.yaml` | Same pattern for a **test** Filestore instance (different handle/IP/size as appropriate). |
| `filestore-test-deployment.yaml` | Sample **Deployment** (or related objects) that mounts the test PVC—use as a template for verifying mount and permissions. |

---

## Usage

1. Ensure the **Filestore CSI driver** is installed on the cluster and a **StorageClass** exists (e.g. `filestore-sc`).
2. Create a **`PersistentVolumeClaim`** that references the StorageClass (not always committed in this folder—add per namespace).
3. Apply the PV YAML, then the PVC, then workloads.

Cross-check [GKE Filestore CSI documentation](https://cloud.google.com/kubernetes-engine/docs/how-to/persistent-volumes/filestore-csi-driver) for current `volumeHandle` format and networking (VPC, IP ranges).

---

## Related in Project

- GPU / driver setup: [`../gpu-operator-setup.md`](../gpu-operator-setup.md) (general cluster GPU notes; not Filestore-specific).
