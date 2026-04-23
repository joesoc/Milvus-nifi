# Architecture Overview

## What This Stack Does

You send text to a single HTTP endpoint. Behind the scenes, the text gets converted into a vector (a list of 384 numbers that captures its semantic meaning), stored in Milvus, and you can later search for similar text using the same endpoint.

```
Your app / curl
     │
     │ POST /ingest  {"text": "..."}
     ▼
┌─────────────────────────────────────────────────────────┐
│  Apache NiFi (port 8888)                                │
│                                                         │
│  [ListenHTTP] ──► [Groovy Script] ──► [InvokeHTTP]     │
│       ▲               │                     │           │
│  receive JSON    calls embed svc       POSTs to Milvus  │
└───────────────────────┼─────────────────────┼───────────┘
                        │                     │
                        ▼                     ▼
              ┌──────────────────┐   ┌─────────────────────┐
              │ Embedding Service│   │ Milvus              │
              │ (port 8080)      │   │ (port 19530)        │
              │                  │   │                      │
              │ text → 384-dim   │   │ stores & indexes     │
              │ float vector     │   │ vectors for search   │
              └──────────────────┘   └─────────────────────┘
```

## Components

| Container | Image | Port | Purpose |
|-----------|-------|------|---------|
| `embedding-service` | custom Python | 8080 | Converts text → float vectors using `all-MiniLM-L6-v2` |
| `nifi` | apache/nifi:1.28.1 | 8443 (UI), 8888 (ingest) | Orchestrates the pipeline: receive → embed → store |
| `milvus-standalone` | milvusdb/milvus:v2.5.0 | 19530 | Vector database |
| `milvus-etcd` | quay.io/coreos/etcd | — | Metadata store for Milvus |
| `milvus-minio` | minio/minio | 9001 (console) | Object storage for Milvus segments |
| `milvus-attu` | zilliz/attu | 3000 | Web UI for browsing Milvus collections |

## Data Flow (step by step)

1. **Ingest request** — you POST JSON to `http://localhost:8888/ingest`
2. **ListenHTTP** — NiFi's built-in processor receives the HTTP request, wraps it as a FlowFile
3. **Groovy Script** — reads the `text` field, calls `embedding-service:8080/embed`, gets back a 384-element float array
4. **InvokeHTTP** — POSTs the vector + original text to `milvus:19530/v2/vectordb/entities/insert`
5. **Milvus** — stores the record and updates the IVF_FLAT index for fast cosine-similarity search

## The Embedding Model

- **Model**: `sentence-transformers/all-MiniLM-L6-v2`
- **Output dimension**: 384 floats
- **Similarity metric**: Cosine similarity (stored vectors are L2-normalised)
- **Why this model**: Fast (runs on CPU), ~80 MB, strong quality for English semantic search. Swap for `all-mpnet-base-v2` (768-dim) for higher accuracy at the cost of speed.

## Milvus Collection Schema

Collection name: `documents`

| Field | Type | Notes |
|-------|------|-------|
| `id` | VARCHAR(128) | Primary key — you supply a UUID, or the Groovy script generates one |
| `text` | VARCHAR(65535) | The original source text |
| `source` | VARCHAR(512) | Optional tag (e.g. filename, URL) |
| `vector` | FLOAT_VECTOR(384) | The embedding — indexed with IVF_FLAT / COSINE |

Dynamic fields are enabled, so you can add extra metadata to any insert.
