#!/usr/bin/env python3
"""
init_milvus.py
==============
Creates the 'documents' collection in Milvus with:
  - id        : VARCHAR primary key (auto-assigned UUID by this script)
  - text      : VARCHAR up to 65 535 chars (original source text)
  - vector    : FLOAT_VECTOR 384-dim  (all-MiniLM-L6-v2 output)
  - source    : VARCHAR  (optional provenance tag)

Also creates a COSINE IVF_FLAT index on the vector field so similarity
search works immediately.

Usage
-----
    pip install pymilvus
    python scripts/init_milvus.py [--host localhost] [--port 19530]
"""

import argparse
import sys
import time

from pymilvus import (
    Collection,
    CollectionSchema,
    DataType,
    FieldSchema,
    MilvusClient,
    connections,
    utility,
)

COLLECTION = "documents"
VECTOR_DIM = 384          # must match embedding-service model (all-MiniLM-L6-v2)
MAX_TEXT_LEN = 65_535
MAX_ID_LEN = 128
MAX_SOURCE_LEN = 512


def wait_for_milvus(host: str, port: int, timeout: int = 120) -> None:
    print(f"Waiting for Milvus at {host}:{port} …", end="", flush=True)
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            connections.connect("default", host=host, port=str(port))
            print(" connected!")
            return
        except Exception:
            print(".", end="", flush=True)
            time.sleep(3)
    print()
    sys.exit("ERROR: Milvus did not become ready in time.")


def create_collection(drop_if_exists: bool = False) -> Collection:
    if utility.has_collection(COLLECTION):
        if drop_if_exists:
            print(f"Dropping existing collection '{COLLECTION}' …")
            utility.drop_collection(COLLECTION)
        else:
            print(f"Collection '{COLLECTION}' already exists — skipping creation.")
            return Collection(COLLECTION)

    schema = CollectionSchema(
        fields=[
            FieldSchema(
                name="id",
                dtype=DataType.VARCHAR,
                is_primary=True,
                auto_id=False,
                max_length=MAX_ID_LEN,
                description="Unique document ID (UUID recommended)",
            ),
            FieldSchema(
                name="text",
                dtype=DataType.VARCHAR,
                max_length=MAX_TEXT_LEN,
                description="Source text",
            ),
            FieldSchema(
                name="source",
                dtype=DataType.VARCHAR,
                max_length=MAX_SOURCE_LEN,
                default_value="",
                description="Optional provenance tag (URL, filename, etc.)",
            ),
            FieldSchema(
                name="vector",
                dtype=DataType.FLOAT_VECTOR,
                dim=VECTOR_DIM,
                description="384-dim sentence embedding",
            ),
        ],
        description="Document semantic search collection",
        enable_dynamic_field=True,   # allows extra fields in inserts
    )

    col = Collection(name=COLLECTION, schema=schema)
    print(f"Collection '{COLLECTION}' created.")

    # IVF_FLAT works on both CPU and GPU; nlist=128 is fine for small datasets.
    # Bump nlist to 1024+ for millions of vectors.
    index_params = {
        "metric_type": "COSINE",
        "index_type": "IVF_FLAT",
        "params": {"nlist": 128},
    }
    col.create_index(field_name="vector", index_params=index_params)
    print("Vector index (IVF_FLAT / COSINE) created.")

    col.load()
    print("Collection loaded into memory — ready for queries.")
    return col


def print_summary(col: Collection) -> None:
    print("\n── Collection summary ──────────────────")
    print(f"  Name      : {col.name}")
    print(f"  Entities  : {col.num_entities}")
    print(f"  Schema    :")
    for f in col.schema.fields:
        extra = ""
        if hasattr(f, "max_length"):
            extra = f" max_len={f.max_length}"
        if hasattr(f, "dim") and f.dim:
            extra = f" dim={f.dim}"
        print(f"    {f.name:<12} {f.dtype.name:<20}{extra}")
    print("────────────────────────────────────────\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Initialise Milvus collections")
    parser.add_argument("--host", default="localhost")
    parser.add_argument("--port", default=19530, type=int)
    parser.add_argument(
        "--drop",
        action="store_true",
        help="Drop existing collection before recreating",
    )
    args = parser.parse_args()

    wait_for_milvus(args.host, args.port)
    col = create_collection(drop_if_exists=args.drop)
    print_summary(col)
    print("Done. Milvus is ready to accept vectors.")


if __name__ == "__main__":
    main()
