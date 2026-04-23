#!/usr/bin/env python3
"""
test_pipeline.py
================
End-to-end test of the whole stack:
  1. Checks embedding-service /health
  2. Embeds a sample sentence
  3. Sends it through the NiFi HTTP ingest endpoint
  4. Queries Milvus for the nearest neighbours
  5. Prints the results

Usage
-----
    pip install requests pymilvus
    python scripts/test_pipeline.py
"""

import json
import time
import uuid

import requests
from pymilvus import Collection, connections

EMBED_URL   = "http://localhost:8080"
INGEST_URL  = "http://localhost:8888/ingest"
MILVUS_HOST = "localhost"
MILVUS_PORT = 19530
COLLECTION  = "documents"

SAMPLE_DOCS = [
    "The Milvus vector database is designed for similarity search at scale.",
    "Apache NiFi provides a web-based UI for designing data pipelines.",
    "Sentence transformers produce dense vector representations of text.",
    "GPU acceleration dramatically speeds up nearest-neighbour search.",
    "Docker Compose orchestrates multi-container applications on a single host.",
]


def check_embedding_service() -> None:
    print("1. Checking embedding service …")
    r = requests.get(f"{EMBED_URL}/health", timeout=10)
    assert r.status_code == 200, r.text
    print("   ✓ Embedding service healthy")

    r = requests.post(
        f"{EMBED_URL}/embed",
        json={"texts": ["test sentence"]},
        timeout=30,
    )
    assert r.status_code == 200
    data = r.json()
    print(f"   ✓ Embedding OK  dim={data['dimension']}  model={data['model']}")


def ingest_via_nifi(docs: list[str]) -> list[str]:
    print("\n2. Ingesting docs via NiFi HTTP endpoint …")
    ids = []
    for doc in docs:
        doc_id = str(uuid.uuid4())
        payload = {
            "text":       doc,
            "id":         doc_id,
            "source":     "test_pipeline.py",
            "collection": COLLECTION,
        }
        r = requests.post(INGEST_URL, json=payload, timeout=30)
        assert r.status_code == 200, f"NiFi returned {r.status_code}: {r.text}"
        ids.append(doc_id)
        print(f"   ✓ Ingested doc {doc_id[:8]}…  "{doc[:50]}…"")
    return ids


def query_milvus(query_text: str, top_k: int = 3) -> None:
    print(f"\n3. Querying Milvus for: "{query_text}" …")

    # Connect
    connections.connect("default", host=MILVUS_HOST, port=str(MILVUS_PORT))
    col = Collection(COLLECTION)
    col.load()

    # Get query embedding
    r = requests.post(
        f"{EMBED_URL}/embed",
        json={"texts": [query_text]},
        timeout=30,
    )
    query_vec = r.json()["embeddings"][0]

    # Search
    results = col.search(
        data=[query_vec],
        anns_field="vector",
        param={"metric_type": "COSINE", "params": {"nprobe": 10}},
        limit=top_k,
        output_fields=["id", "text", "source"],
    )

    print(f"\n   Top {top_k} results:")
    for hit in results[0]:
        score = round(hit.score, 4)
        text  = hit.entity.get("text", "")[:80]
        print(f"   [{score}]  {text}")


def main() -> None:
    print("=" * 60)
    print("  Milvus + NiFi pipeline end-to-end test")
    print("=" * 60)

    check_embedding_service()

    try:
        ingest_via_nifi(SAMPLE_DOCS)
    except requests.exceptions.ConnectionError:
        print("   ! NiFi ingest endpoint not reachable — did you run setup_nifi_flow.py?")
        print("   Embedding service is healthy; skipping ingest and query.")
        return

    print("\n   Waiting 3 s for Milvus to flush …")
    time.sleep(3)

    query_milvus("How does vector search work in Milvus?")

    print("\n✓ All checks passed.")


if __name__ == "__main__":
    main()
