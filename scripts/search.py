#!/usr/bin/env python3
"""
search.py
=========
Semantic search against the Milvus 'documents' collection.

Usage
-----
    python scripts/search.py "your query text"
    python scripts/search.py "your query text" --top 10
    python scripts/search.py "your query text" --source myfile.txt
    python scripts/search.py "your query text" --min-score 0.5

Run directly from the host (stack must be running):
    python3 scripts/search.py "your query"

Run via Docker (when on a different machine or network):
    docker run --rm --network milvus-nifi_milvus-net \\
      -v $(pwd)/scripts:/scripts \\
      python:3.11-slim \\
      bash -c "pip install requests -q && python /scripts/search.py 'your query' \\
               --milvus-url http://milvus:19530 --embed-url http://embedding-service:8080"
"""

import argparse
import sys

import requests

EMBED_URL   = "http://localhost:8080"
MILVUS_URL  = "http://localhost:19530"
COLLECTION  = "documents"


def get_embedding(text: str, embed_url: str) -> list[float]:
    try:
        r = requests.post(f"{embed_url}/embed", json={"texts": [text]}, timeout=30)
        r.raise_for_status()
        return r.json()["embeddings"][0]
    except requests.exceptions.ConnectionError:
        sys.exit("ERROR: Cannot reach embedding service. Is the stack running?")


def flush(milvus_url: str) -> None:
    requests.post(f"{milvus_url}/v2/vectordb/collections/flush",
                  json={"collectionName": COLLECTION}, timeout=30)


def search(query: str, top_k: int, source: str | None, min_score: float,
           milvus_url: str, embed_url: str) -> None:

    flush(milvus_url)
    vec = get_embedding(query, embed_url)

    payload: dict = {
        "collectionName": COLLECTION,
        "data": [vec],
        "annsField": "vector",
        "limit": top_k,
        "outputFields": ["id", "text", "source"],
        "searchParams": {"metricType": "COSINE", "params": {"nprobe": 128}},
    }
    if source:
        payload["filter"] = f"source == '{source}'"

    try:
        r = requests.post(f"{milvus_url}/v2/vectordb/entities/search",
                          json=payload, timeout=30)
        r.raise_for_status()
    except requests.exceptions.ConnectionError:
        sys.exit("ERROR: Cannot reach Milvus. Is the stack running?")

    data = r.json()
    if data.get("code") != 0:
        sys.exit(f"Milvus error: {data.get('message', data)}")

    all_hits = data["data"]
    hits = [h for h in all_hits if h.get("distance", 0) >= min_score] \
           if min_score is not None else all_hits

    print(f'\nQuery : "{query}"')
    if source:
        print(f"Filter: source == {source!r}")
    score_label = f">= {min_score}" if min_score is not None else "all"
    print(f"Top   : {top_k}   Score: {score_label}\n")
    print(f"{'#':<4} {'Score':<8} {'Source':<20} Text")
    print("─" * 80)

    if not hits:
        print("  No results above the minimum score threshold.")
        return

    for i, hit in enumerate(hits, 1):
        score  = hit.get("distance", 0)
        text   = hit.get("text", "")
        src    = hit.get("source", "") or "—"
        display   = text if len(text) <= 55 else text[:52] + "…"
        src_short = src  if len(src)  <= 18 else src[:15]  + "…"
        print(f"{i:<4} {score:<8.4f} {src_short:<20} {display}")

    print()
    top = hits[0]
    print("── Top result (full text) " + "─" * 54)
    print(f"ID    : {top.get('id', '')}")
    print(f"Score : {top.get('distance', 0):.4f}")
    print(f"Source: {top.get('source', '') or '—'}")
    print(f"Text  :\n{top.get('text', '')}")
    print("─" * 80)


def main() -> None:
    parser = argparse.ArgumentParser(description="Semantic search over stored documents")
    parser.add_argument("query", help="The search query text")
    parser.add_argument("--top", type=int, default=5, metavar="N",
                        help="Number of results to return (default: 5)")
    parser.add_argument("--source", metavar="TAG",
                        help="Filter results to a specific source tag")
    parser.add_argument("--min-score", type=float, default=None, metavar="SCORE",
                        help="Minimum cosine similarity score, e.g. 0.3 (default: show all)")
    parser.add_argument("--milvus-url", default=MILVUS_URL)
    parser.add_argument("--embed-url", default=EMBED_URL)
    args = parser.parse_args()

    search(args.query, args.top, args.source, args.min_score,
           milvus_url=args.milvus_url, embed_url=args.embed_url)


if __name__ == "__main__":
    main()
