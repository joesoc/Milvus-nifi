# API Reference

## Ingest Endpoint (via NiFi)

**POST** `http://localhost:8888/ingest`

This is the main endpoint you'll use. Send text here and it gets vectorised and stored in Milvus automatically.

### Request

```json
{
  "text":       "The text you want to store and make searchable",
  "id":         "optional-uuid-string",
  "source":     "optional tag e.g. filename or URL",
  "collection": "documents"
}
```

| Field | Required | Default | Description |
|-------|----------|---------|-------------|
| `text` | yes | — | The content to embed and store |
| `id` | no | random UUID | Unique ID for the document. Supplying your own lets you update or delete by ID later |
| `source` | no | `""` | Provenance tag — useful for filtering where a document came from |
| `collection` | no | `"documents"` | Milvus collection to insert into |

### Response

HTTP 200 with an empty body means NiFi accepted the FlowFile. Storage in Milvus happens asynchronously within ~1 second.

### Example

```bash
curl -X POST http://localhost:8888/ingest \
  -H "Content-Type: application/json" \
  -d '{
    "text": "Apache NiFi makes it easy to automate data flows.",
    "id": "doc-001",
    "source": "manual"
  }'
```

---

## Embedding Service

Direct access to the embedding model — useful if you want to generate vectors without going through NiFi.

### GET /health

```bash
curl http://localhost:8080/health
# {"status":"ok","model_loaded":true}
```

### GET /info

```bash
curl http://localhost:8080/info
# {"model":"all-MiniLM-L6-v2","dimension":384}
```

### POST /embed

Embed one or more texts in a single call.

```bash
curl -X POST http://localhost:8080/embed \
  -H "Content-Type: application/json" \
  -d '{"texts": ["first sentence", "second sentence"]}'
```

Response:
```json
{
  "embeddings": [[0.023, -0.11, ...], [0.087, 0.034, ...]],
  "model": "all-MiniLM-L6-v2",
  "dimension": 384,
  "count": 2
}
```

### POST /embed/single

Convenience wrapper for a single string.

```bash
curl -X POST http://localhost:8080/embed/single \
  -H "Content-Type: application/json" \
  -d '{"text": "just one sentence"}'
```

Response:
```json
{
  "embedding": [0.023, -0.11, ...],
  "model": "all-MiniLM-L6-v2",
  "dimension": 384
}
```

---

## Milvus REST API (direct)

Milvus exposes its own REST API at port 19530. You can bypass NiFi and insert/query directly if needed.

### Insert a vector directly

```bash
curl -X POST http://localhost:19530/v2/vectordb/entities/insert \
  -H "Content-Type: application/json" \
  -d '{
    "collectionName": "documents",
    "data": [{
      "id": "direct-insert-001",
      "text": "Inserted directly via Milvus REST API",
      "source": "direct",
      "vector": [0.023, -0.11, ...]   # 384 floats
    }]
  }'
```

### Search for similar documents

```bash
curl -X POST http://localhost:19530/v2/vectordb/entities/search \
  -H "Content-Type: application/json" \
  -d '{
    "collectionName": "documents",
    "data": [[0.023, -0.11, ...]],
    "annsField": "vector",
    "limit": 5,
    "outputFields": ["id", "text", "source"]
  }'
```

---

---

## Search Script

Run semantic search from your terminal — no Docker needed:

```bash
python3 scripts/search.py "your query here"
python3 scripts/search.py "your query here" --top 10
python3 scripts/search.py "your query here" --source myfile.txt
python3 scripts/search.py "your query here" --min-score 0.4
```

| Flag | Default | Description |
|------|---------|-------------|
| `--top N` | 5 | Number of results to return |
| `--source TAG` | — | Filter to a specific source tag |
| `--min-score N` | 0.0 | Only show results above this cosine similarity score |
| `--milvus-url URL` | `http://localhost:19530` | Override Milvus address |
| `--embed-url URL` | `http://localhost:8080` | Override embedding service address |

---

## Inspect Script

Browse and manage the collection from your terminal:

```bash
python3 scripts/inspect.py stats               # row count, index, schema
python3 scripts/inspect.py list                # all documents (paginated)
python3 scripts/inspect.py list --source TAG   # filter by source tag
python3 scripts/inspect.py sources             # source tag breakdown
python3 scripts/inspect.py get <id>            # fetch one document by ID
python3 scripts/inspect.py similar <id>        # find docs similar to a stored doc
python3 scripts/inspect.py delete <id> [<id>]  # delete by ID (asks to confirm)
```

---

## End-to-End Test Script

Verifies the whole pipeline in one go:

```bash
python3 scripts/test_pipeline.py
```

This will:
1. Check the embedding service is healthy
2. Ingest 5 sample documents through NiFi
3. Query Milvus for the top 3 most similar documents to a test query
4. Print results with similarity scores
