"""
Embedding microservice
======================
Converts text to dense float vectors using sentence-transformers.

Endpoints
---------
GET  /health          → liveness probe
GET  /info            → model info (name, dimension)
POST /embed           → embed one or more texts
POST /embed/single    → convenience wrapper for a single string
"""

from __future__ import annotations

import time
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from sentence_transformers import SentenceTransformer

# ── Model configuration ──────────────────────────────────────────────────────
# all-MiniLM-L6-v2 → 384-dim, ~80 MB, fast and solid for semantic search.
# Swap for 'all-mpnet-base-v2' (768-dim) if you need higher quality.
MODEL_NAME = "all-MiniLM-L6-v2"
VECTOR_DIM = 384

app = FastAPI(title="Embedding Service", version="1.0.0")

# Loaded once at startup; subsequent requests reuse the in-memory model.
_model: SentenceTransformer | None = None


@app.on_event("startup")
def load_model() -> None:
    global _model
    print(f"Loading model '{MODEL_NAME}' …")
    t0 = time.time()
    _model = SentenceTransformer(MODEL_NAME)
    print(f"Model ready in {time.time() - t0:.1f}s  dim={VECTOR_DIM}")


# ── Request / Response schemas ───────────────────────────────────────────────

class EmbedRequest(BaseModel):
    texts: list[str] = Field(..., min_length=1, description="List of strings to embed")
    normalize: bool = Field(True, description="L2-normalise vectors (recommended for cosine similarity)")


class EmbedResponse(BaseModel):
    embeddings: list[list[float]]
    model: str
    dimension: int
    count: int


class SingleEmbedRequest(BaseModel):
    text: str
    normalize: bool = True


class SingleEmbedResponse(BaseModel):
    embedding: list[float]
    model: str
    dimension: int


# ── Endpoints ────────────────────────────────────────────────────────────────

@app.get("/health")
def health() -> dict[str, Any]:
    return {"status": "ok", "model_loaded": _model is not None}


@app.get("/info")
def info() -> dict[str, Any]:
    return {"model": MODEL_NAME, "dimension": VECTOR_DIM}


@app.post("/embed", response_model=EmbedResponse)
def embed(req: EmbedRequest) -> EmbedResponse:
    if _model is None:
        raise HTTPException(503, "Model not yet loaded")
    vecs = _model.encode(req.texts, normalize_embeddings=req.normalize).tolist()
    return EmbedResponse(
        embeddings=vecs,
        model=MODEL_NAME,
        dimension=VECTOR_DIM,
        count=len(vecs),
    )


@app.post("/embed/single", response_model=SingleEmbedResponse)
def embed_single(req: SingleEmbedRequest) -> SingleEmbedResponse:
    if _model is None:
        raise HTTPException(503, "Model not yet loaded")
    vec = _model.encode([req.text], normalize_embeddings=req.normalize)[0].tolist()
    return SingleEmbedResponse(embedding=vec, model=MODEL_NAME, dimension=VECTOR_DIM)
