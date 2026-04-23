# Upgrading to GPU Mode

The stack currently runs Milvus on CPU. Your machine has an NVIDIA T600 Laptop GPU (4 GB VRAM, driver 581.95) which can accelerate similarity search — useful once you have millions of vectors.

## Why bother?

- GPU-accelerated IVF_FLAT / HNSW search is 5-50x faster at scale
- The T600's 4 GB VRAM is enough for index structures up to ~10M 384-dim vectors

## Steps

### 1. Install nvidia-container-toolkit

```bash
sudo bash scripts/install_gpu_support.sh
```

This script:
- Adds the NVIDIA container toolkit APT repo
- Installs `nvidia-container-toolkit`
- Configures the Docker daemon to expose GPUs to containers
- Restarts Docker
- Runs a quick verification (`nvidia-smi` inside a container)

### 2. Edit docker-compose.yml

Swap the Milvus image and add the GPU resource reservation back:

```yaml
milvus:
  image: milvusdb/milvus:v2.5.0-gpu   # was: v2.5.0
  deploy:
    resources:
      reservations:
        devices:
          - driver: nvidia
            count: 1
            capabilities: [gpu]
```

### 3. Recreate the Milvus container

```bash
docker compose up -d milvus
```

Milvus will detect the GPU at startup and log something like `GPU device 0 is available`.

### 4. Verify

```bash
docker logs milvus-standalone | grep -i gpu
```

You should see GPU detection lines. The rest of the stack (NiFi, embedding service, Attu) is unaffected.

## Note on the embedding service

The embedding service (`all-MiniLM-L6-v2`) runs on CPU by default — sentence-transformers is fast enough on CPU for typical ingest rates. If you need GPU inference there too, change the Dockerfile base image to a CUDA-enabled Python image and remove the `--index-url cpu` torch flag.
