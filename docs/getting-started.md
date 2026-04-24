# Getting Started

## Prerequisites

- Docker Desktop or Docker Engine + Compose plugin
- ~5 GB free disk (images + model weights)
- NVIDIA GPU is optional — the stack runs fine on CPU

## 1. Start the Stack

```bash
cd milvus-nifi
docker compose up -d --build
```

This pulls images (first run takes a few minutes) and builds the embedding service. Services start in dependency order: etcd → minio → milvus → embedding-service → nifi.

Check that everything is healthy:

```bash
docker compose ps
```

All containers should show `healthy` or `running`. Milvus can take up to 2 minutes to initialise on first boot.

## 2. Create the Milvus Collection

Run once after Milvus is healthy:

```bash
pip install pymilvus
python scripts/init_milvus.py
```

This creates the `documents` collection with the correct schema and vector index. Safe to re-run — it skips creation if the collection already exists. Use `--drop` to wipe and recreate:

```bash
python scripts/init_milvus.py --drop
```

## 3. Configure the NiFi Flow

NiFi needs its processing pipeline set up via its REST API:

```bash
pip install requests
python scripts/setup_nifi_flow.py
```

Wait until you see the success banner — NiFi typically takes 60–90 seconds to boot. The script polls and retries automatically.

## 4. Send Your First Document

```bash
curl -X POST http://localhost:8888/ingest \
  -H "Content-Type: application/json" \
  -d '{"text": "Hello world — this is my first vector document!"}'
```

You should get HTTP 200 back.

## 5. Search and Inspect

Scripts run directly from your terminal — no Docker required:

```bash
# Semantic search
python3 scripts/search.py "your query text"
python3 scripts/search.py "your query text" --top 10 --min-score 0.3

# Browse the collection
python3 scripts/inspect.py stats        # row count and schema
python3 scripts/inspect.py list         # all documents
python3 scripts/inspect.py sources      # breakdown by source tag
```

See [api-reference.md](api-reference.md) for the full list of flags and commands.

## 6. Verify in the Attu UI

Open http://localhost:3000 in your browser. Click on the `documents` collection → Query Data. You should see your document with its vector.

## Ports at a Glance

| URL | What it is |
|-----|-----------|
| `http://localhost:8888/ingest` | **Main ingest endpoint** — POST text here |
| `http://localhost:8080/health` | Embedding service health check |
| `http://localhost:8080/embed` | Embedding service — POST `{"texts": [...]}` |
| `https://localhost:8443/nifi` | NiFi UI (admin / adminpassword123) |
| `http://localhost:3000` | Attu — Milvus web UI |
| `http://localhost:9001` | MinIO console (minioadmin / minioadmin) |
| `http://localhost:19530` | Milvus gRPC + REST API |

## Stopping and Restarting

```bash
docker compose down          # stop containers, keep data
docker compose down -v       # stop and delete all volumes (wipes Milvus data)
docker compose up -d         # restart (no rebuild needed unless code changed)
```
