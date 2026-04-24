# Milvus + NiFi Vector Ingestion Stack

A self-hosted pipeline that accepts text over HTTP, converts it to a vector embedding, and stores it in Milvus for semantic similarity search.

```
POST /ingest {"text": "..."}
       │
       ▼
   Apache NiFi
       │  calls
       ▼
 Embedding Service  ──►  384-dim float vector
       │
       ▼
     Milvus  ──►  indexed for cosine similarity search
```

## What's in the box

| Component | Purpose |
|-----------|---------|
| **Apache NiFi** | Orchestrates the pipeline — receives HTTP, calls the embedder, inserts into Milvus |
| **Embedding Service** | FastAPI app that runs `all-MiniLM-L6-v2` to convert text → 384-dim vectors |
| **Milvus** | Vector database that stores and indexes the embeddings |
| **Attu** | Web UI for browsing and querying Milvus collections |
| **MinIO** | Object storage used internally by Milvus |
| **etcd** | Metadata store used internally by Milvus |

## Quick start

### 1. Start the stack

```bash
docker compose up -d --build
```

First run pulls ~3 GB of images and builds the embedding service. Wait until all containers show `healthy`:

```bash
docker compose ps
```

### 2. Create the Milvus collection

Run once after Milvus is healthy:

```bash
docker run --rm --network milvus-nifi_milvus-net \
  -v $(pwd)/scripts:/scripts \
  python:3.11-slim \
  bash -c "pip install pymilvus -q && python /scripts/init_milvus.py --host milvus"
```

### 3. Set up the NiFi flow

```bash
# Get the NiFi container's IP first
NIFI_IP=$(docker inspect -f '{{range.NetworkSettings.Networks}}{{.IPAddress}}{{end}}' nifi)

docker run --rm --network milvus-nifi_milvus-net \
  -v $(pwd)/scripts:/scripts \
  python:3.11-slim \
  bash -c "pip install requests -q && python /scripts/setup_nifi_flow.py --nifi https://${NIFI_IP}:8443"
```

### 4. Send your first document

```bash
curl -X POST http://localhost:8888/ingest \
  -H "Content-Type: application/json" \
  -d '{"text": "Hello — this is my first searchable document."}'
```

## Sending documents

**POST** `http://localhost:8888/ingest`

```json
{
  "text":       "The content you want to store and search",
  "id":         "optional-unique-id",
  "source":     "optional tag e.g. filename or URL",
  "collection": "documents"
}
```

`text` is the only required field. A random UUID is assigned as `id` if you don't supply one.

## Searching and inspecting

Both scripts run directly from the terminal once the stack is up:

```bash
# Semantic search
python3 scripts/search.py "how does vector search work"
python3 scripts/search.py "NiFi pipelines" --top 10 --min-score 0.3 --source docs

# Browse the collection
python3 scripts/inspect.py stats              # row count, index, schema
python3 scripts/inspect.py list               # paginated document list
python3 scripts/inspect.py list --source TAG  # filter by source
python3 scripts/inspect.py sources            # breakdown by source tag
python3 scripts/inspect.py get <id>           # fetch one document
python3 scripts/inspect.py similar <id>       # find similar documents
python3 scripts/inspect.py delete <id>        # delete by ID
```

## Ports

| URL | What it is |
|-----|-----------|
| `http://localhost:8888/ingest` | Main ingest endpoint |
| `http://localhost:8080/health` | Embedding service health |
| `https://localhost:8443/nifi` | NiFi UI — admin / adminpassword123 |
| `http://localhost:3000` | Attu — Milvus web UI |
| `http://localhost:9001` | MinIO console — minioadmin / minioadmin |

## Project layout

```
milvus-nifi/
├── docker-compose.yml          # Full stack definition
├── embedding_service/
│   ├── main.py                 # FastAPI embedding server
│   ├── requirements.txt
│   └── Dockerfile
├── scripts/
│   ├── init_milvus.py          # Creates the Milvus collection and index
│   ├── setup_nifi_flow.py      # Wires the NiFi pipeline via REST API
│   ├── test_pipeline.py        # End-to-end test
│   └── install_gpu_support.sh  # Enable GPU acceleration (optional)
└── docs/
    ├── architecture.md         # How the pieces fit together
    ├── getting-started.md      # Detailed setup walkthrough
    ├── api-reference.md        # Full API docs with examples
    └── gpu-upgrade.md          # Switching to GPU-accelerated Milvus
```

## GPU acceleration

The stack runs on CPU by default. Your machine has an NVIDIA T600 GPU available — see [docs/gpu-upgrade.md](docs/gpu-upgrade.md) for how to enable it.

## Stopping the stack

```bash
docker compose down        # stop, keep data
docker compose down -v     # stop and wipe all data
```
