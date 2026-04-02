After installing the GPU Operator, run the CUDA sample pod:

```bash
kubectl apply -f cuda-vectoradd.yaml
```

The pod starts, runs the vectorAdd command, and then exits.

### View logs

```bash
kubectl logs pod/cuda-vectoradd
```

Example output:

```
[Vector addition of 50000 elements]
Copy input data from the host memory to the CUDA device
CUDA kernel launch with 196 blocks of 256 threads
Copy output data from the CUDA device to the host memory
Test PASSED
Done
```
