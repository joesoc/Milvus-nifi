#!/usr/bin/env python3
"""
inspect.py
==========
Browse and manage the Milvus 'documents' collection.

Commands
--------
    stats                    Show collection stats (row count, index info)
    list   [--source TAG]    List stored documents (paginated)
    get    <id>              Fetch a single document by ID
    delete <id> [<id> …]    Delete one or more documents by ID
    sources                  List all distinct source tags and their counts
    similar <id>             Find documents similar to an existing stored doc

Run directly from the host (stack must be running):
    python3 scripts/inspect.py <command>

Run via Docker (when on a different machine or network):
    docker run --rm --network milvus-nifi_milvus-net \\
      -v $(pwd)/scripts:/scripts \\
      python:3.11-slim \\
      bash -c "pip install requests -q && python /scripts/inspect.py <command> \\
               --milvus-url http://milvus:19530 --embed-url http://embedding-service:8080"
"""

import argparse
import sys
from collections import Counter

import requests

EMBED_URL  = "http://localhost:8080"
MILVUS_URL = "http://localhost:19530"
COLLECTION = "documents"


def milvus(path: str, payload: dict, milvus_url: str) -> dict:
    try:
        r = requests.post(f"{milvus_url}/v2/vectordb/{path}",
                          json=payload, timeout=30)
        r.raise_for_status()
    except requests.exceptions.ConnectionError:
        sys.exit("ERROR: Cannot reach Milvus. Is the stack running?")
    data = r.json()
    if data.get("code") != 0:
        sys.exit(f"Milvus error: {data.get('message', data)}")
    return data


def get_embedding(text: str, embed_url: str) -> list[float]:
    try:
        r = requests.post(f"{embed_url}/embed", json={"texts": [text]}, timeout=30)
        r.raise_for_status()
        return r.json()["embeddings"][0]
    except requests.exceptions.ConnectionError:
        sys.exit("ERROR: Cannot reach embedding service. Is the stack running?")


# ── Commands ─────────────────────────────────────────────────────────────────

def cmd_stats(args) -> None:
    data = milvus("collections/get_stats", {"collectionName": COLLECTION}, args.milvus_url)
    desc = milvus("collections/describe", {"collectionName": COLLECTION}, args.milvus_url)

    row_count = data["data"]["rowCount"]
    fields    = desc["data"]["fields"]
    indexes   = desc["data"].get("indexes", [])
    idx       = indexes[0] if indexes else {}

    print("── Collection stats ─────────────────────────────────")
    print(f"  Name        : {COLLECTION}")
    print(f"  Documents   : {row_count:,}")
    print(f"  Index type  : {idx.get('indexType', '—')}")
    print(f"  Metric      : {idx.get('metricType', '—')}")
    print(f"  Schema      :")
    for f in fields:
        extra = f" dim={f['params']['dim']}" if "dim" in f.get("params", {}) else \
                f" max={f['params']['max_length']}" if "max_length" in f.get("params", {}) else ""
        print(f"    {f['name']:<12} {f['type']}{extra}")
    print("─────────────────────────────────────────────────────")


def cmd_list(args) -> None:
    payload: dict = {
        "collectionName": COLLECTION,
        "outputFields": ["id", "text", "source"],
        "limit": args.limit,
        "offset": args.offset,
    }
    if args.source:
        payload["filter"] = f"source == '{args.source}'"

    data = milvus("entities/query", payload, args.milvus_url)
    rows = data["data"]

    header = f"source == {args.source!r}" if args.source else "all documents"
    print(f"\n{len(rows)} document(s) [{header}]  offset={args.offset}\n")
    print(f"{'ID':<38} {'Source':<20} Text")
    print("─" * 90)
    for row in rows:
        doc_id = row.get("id", "")
        src    = row.get("source", "") or "—"
        text   = row.get("text", "")
        print(f"{doc_id:<38} {src[:18]:<20} {text[:45]}")
    print()


def cmd_get(args) -> None:
    data = milvus("entities/query", {
        "collectionName": COLLECTION,
        "filter": f"id == '{args.id}'",
        "outputFields": ["id", "text", "source"],
    }, args.milvus_url)

    rows = data["data"]
    if not rows:
        print(f"No document found with id={args.id!r}")
        return
    row = rows[0]
    print(f"\nID    : {row['id']}")
    print(f"Source: {row.get('source', '') or '—'}")
    print(f"Text  :\n{row.get('text', '')}\n")


def cmd_delete(args) -> None:
    ids = args.ids
    id_list = ", ".join(f"'{i}'" for i in ids)

    # Verify they exist first
    found_data = milvus("entities/query", {
        "collectionName": COLLECTION,
        "filter": f"id in [{id_list}]",
        "outputFields": ["id"],
    }, args.milvus_url)
    found = found_data["data"]

    if not found:
        print("None of those IDs exist in the collection.")
        return

    print(f"About to delete {len(found)} document(s):")
    for r in found:
        print(f"  {r['id']}")

    confirm = input("Confirm? [y/N] ").strip().lower()
    if confirm != "y":
        print("Aborted.")
        return

    milvus("entities/delete", {
        "collectionName": COLLECTION,
        "filter": f"id in [{id_list}]",
    }, args.milvus_url)
    print(f"Deleted {len(found)} document(s).")


def cmd_sources(args) -> None:
    data = milvus("entities/query", {
        "collectionName": COLLECTION,
        "filter": "id != ''",
        "outputFields": ["source"],
        "limit": 16384,
    }, args.milvus_url)

    counts: Counter = Counter(
        r.get("source", "") or "(none)" for r in data["data"]
    )
    total = sum(counts.values())

    print(f"\n{'Source':<40} {'Count':>8}")
    print("─" * 50)
    for src, count in counts.most_common():
        print(f"{src:<40} {count:>8,}")
    print("─" * 50)
    print(f"{'TOTAL':<40} {total:>8,}\n")


def cmd_similar(args) -> None:
    # Fetch the source document
    found_data = milvus("entities/query", {
        "collectionName": COLLECTION,
        "filter": f"id == '{args.id}'",
        "outputFields": ["id", "text", "source"],
    }, args.milvus_url)

    rows = found_data["data"]
    if not rows:
        print(f"No document found with id={args.id!r}")
        return

    src_doc = rows[0]
    print(f'\nFinding documents similar to:\n  "{src_doc["text"][:80]}"\n')

    vec = get_embedding(src_doc["text"], args.embed_url)

    result = milvus("entities/search", {
        "collectionName": COLLECTION,
        "data": [vec],
        "annsField": "vector",
        "limit": args.top + 1,
        "outputFields": ["id", "text", "source"],
        "searchParams": {"metricType": "COSINE", "params": {"nprobe": 128}},
    }, args.milvus_url)

    print(f"{'#':<4} {'Score':<8} {'Source':<20} Text")
    print("─" * 80)
    shown = 0
    for hit in result["data"]:
        if hit.get("id") == args.id:
            continue
        text = hit.get("text", "")
        src  = hit.get("source", "") or "—"
        shown += 1
        print(f"{shown:<4} {hit.get('distance', 0):<8.4f} {src[:18]:<20} {text[:50]}")
        if shown >= args.top:
            break
    print()


# ── CLI wiring ────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect and manage the Milvus document collection")
    parser.add_argument("--milvus-url", default=MILVUS_URL)
    parser.add_argument("--embed-url", default=EMBED_URL)
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("stats", help="Collection stats")

    p_list = sub.add_parser("list", help="List documents")
    p_list.add_argument("--source", metavar="TAG", help="Filter by source tag")
    p_list.add_argument("--limit", type=int, default=20, metavar="N")
    p_list.add_argument("--offset", type=int, default=0, metavar="N")

    p_get = sub.add_parser("get", help="Fetch one document by ID")
    p_get.add_argument("id")

    p_del = sub.add_parser("delete", help="Delete documents by ID")
    p_del.add_argument("ids", nargs="+", metavar="ID")

    sub.add_parser("sources", help="List source tags and counts")

    p_sim = sub.add_parser("similar", help="Find documents similar to an existing document")
    p_sim.add_argument("id", help="ID of the reference document")
    p_sim.add_argument("--top", type=int, default=5, metavar="N")

    args = parser.parse_args()

    {
        "stats":   cmd_stats,
        "list":    cmd_list,
        "get":     cmd_get,
        "delete":  cmd_delete,
        "sources": cmd_sources,
        "similar": cmd_similar,
    }[args.command](args)


if __name__ == "__main__":
    main()
