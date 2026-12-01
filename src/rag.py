"""RAG system: ChromaDB + multilingual embeddings over data/*.txt.

Design notes:
  - Lazy loading of the embedding model (avoids blocking at import).
  - Auto-index on first search if collection is empty.
  - Cosine similarity (better than L2 for sentence embeddings).
  - Deterministic chunk IDs (idempotent re-indexing).
  - Optional injection of a custom EmbeddingFunction (for tests).
"""
from __future__ import annotations

from pathlib import Path
from typing import Iterable, Optional

import chromadb
from chromadb.api.types import Documents, EmbeddingFunction, Embeddings

from src.config import settings
from src.logging_config import get_logger

logger = get_logger(__name__)


# ─────────────────────────────────────────────
# Chunking
# ─────────────────────────────────────────────

def _chunk_text(text: str, size: int, overlap: int) -> list[str]:
    """Split text into overlapping character-based chunks."""
    text = text.strip()
    if not text:
        return []
    if len(text) <= size:
        return [text]
    if overlap >= size:
        overlap = max(0, size // 5)

    chunks: list[str] = []
    start = 0
    n = len(text)
    while start < n:
        end = start + size
        chunks.append(text[start:end])
        if end >= n:
            break
        start = end - overlap
    return chunks


# ─────────────────────────────────────────────
# Embedding function (lazy)
# ─────────────────────────────────────────────

def _default_embedding_fn() -> EmbeddingFunction:
    """Load sentence-transformers model lazily.

    First call downloads the model (~120MB for MiniLM-L12).
    """
    from chromadb.utils.embedding_functions import (
        SentenceTransformerEmbeddingFunction,
    )
    logger.info("Loading embedding model: %s", settings.EMBEDDING_MODEL)
    return SentenceTransformerEmbeddingFunction(model_name=settings.EMBEDDING_MODEL)


# ─────────────────────────────────────────────
# RAG system
# ─────────────────────────────────────────────

class RAGSystem:
    def __init__(
        self,
        persist_dir: str | Path | None = None,
        collection_name: str | None = None,
        embedding_function: Optional[EmbeddingFunction] = None,
        chunk_size: int | None = None,
        chunk_overlap: int | None = None,
    ) -> None:
        self.persist_dir = str(persist_dir or settings.CHROMA_PERSIST_DIR)
        self.collection_name = collection_name or settings.RAG_COLLECTION
        self.chunk_size = int(chunk_size or settings.RAG_CHUNK_SIZE)
        self.chunk_overlap = int(chunk_overlap or settings.RAG_CHUNK_OVERLAP)
        self._embedding_function = embedding_function  # may be None (lazy)
        self._client: Optional[chromadb.ClientAPI] = None
        self._collection = None

    # ─── Lazy init ───

    def _ensure_client(self):
        if self._client is None:
            Path(self.persist_dir).mkdir(parents=True, exist_ok=True)
            self._client = chromadb.PersistentClient(path=self.persist_dir)
        return self._client

    def _ensure_collection(self):
        if self._collection is None:
            client = self._ensure_client()
            if self._embedding_function is None:
                self._embedding_function = _default_embedding_fn()
            self._collection = client.get_or_create_collection(
                name=self.collection_name,
                embedding_function=self._embedding_function,
                metadata={"hnsw:space": "cosine"},
            )
        return self._collection

    # ─── State ───

    def is_empty(self) -> bool:
        try:
            return self._ensure_collection().count() == 0
        except Exception:
            return True

    def count(self) -> int:
        try:
            return self._ensure_collection().count()
        except Exception:
            return 0

    # ─── Indexing ───

    def index_files(self, paths: Iterable[Path], force: bool = False) -> int:
        """Index text files. Returns number of chunks added."""
        paths = [Path(p) for p in paths]
        coll = self._ensure_collection()

        if force:
            logger.info("Forcing re-index of collection %s", self.collection_name)
            try:
                self._ensure_client().delete_collection(self.collection_name)
            except Exception:
                pass
            self._collection = None
            coll = self._ensure_collection()
        elif coll.count() > 0:
            logger.info(
                "Collection already has %d chunks; skipping (use force=True)",
                coll.count(),
            )
            return 0

        ids: list[str] = []
        docs: list[str] = []
        metas: list[dict] = []

        for path in paths:
            if not path.exists():
                logger.warning("RAG file missing: %s", path)
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                logger.error("RAG file is not UTF-8: %s", path)
                continue

            for i, chunk in enumerate(_chunk_text(text, self.chunk_size, self.chunk_overlap)):
                ids.append(f"{path.stem}::{i:04d}")
                docs.append(chunk)
                metas.append({"source": path.name, "chunk_index": i})

        if not ids:
            logger.warning("RAG: no chunks to index")
            return 0

        # Batch-add to avoid huge single calls
        BATCH = 64
        for i in range(0, len(ids), BATCH):
            coll.add(
                ids=ids[i : i + BATCH],
                documents=docs[i : i + BATCH],
                metadatas=metas[i : i + BATCH],
            )

        logger.info("Indexed %d chunks from %d files into '%s'",
                    len(ids), len(paths), self.collection_name)
        return len(ids)

    def index_data_dir(self, force: bool = False) -> int:
        data_dir = Path(settings.DATA_DIR)
        paths = sorted(data_dir.glob("*.txt"))
        return self.index_files(paths, force=force)

    # ─── Search ───

    def search(self, query: str, top_k: int = 4) -> list[dict]:
        if not query or not query.strip():
            return []
        coll = self._ensure_collection()
        if coll.count() == 0:
            return []

        n = min(top_k, coll.count())
        try:
            res = coll.query(query_texts=[query], n_results=n)
        except Exception:
            logger.exception("RAG query failed")
            return []

        docs = res.get("documents", [[]])[0] or []
        metas = res.get("metadatas", [[]])[0] or []
        dists = res.get("distances", [[]])[0] or []

        out: list[dict] = []
        for i, doc in enumerate(docs):
            meta = metas[i] if i < len(metas) else {}
            dist = dists[i] if i < len(dists) else None
            score = max(0.0, 1.0 - float(dist)) if dist is not None else None
            out.append({
                "text": doc,
                "source": (meta or {}).get("source", "unknown"),
                "chunk_index": (meta or {}).get("chunk_index"),
                "score": score,
            })
        return out

    # ─── Reset ───

    def reset(self) -> None:
        try:
            self._ensure_client().delete_collection(self.collection_name)
        except Exception:
            pass
        self._collection = None
        logger.info("RAG collection '%s' reset", self.collection_name)


# ─────────────────────────────────────────────
# Singleton
# ─────────────────────────────────────────────

_singleton: Optional[RAGSystem] = None


def get_rag() -> RAGSystem:
    global _singleton
    if _singleton is None:
        _singleton = RAGSystem()
    return _singleton


# ─────────────────────────────────────────────
# CLI: prebuild the index
#   python -m src.rag
# ─────────────────────────────────────────────

if __name__ == "__main__":
    from src.logging_config import setup_logging
    setup_logging()
    rag = get_rag()
    n = rag.index_data_dir(force=True)
    print(f"✅ Indexed {n} chunks into '{rag.persist_dir}' / '{rag.collection_name}'")
    print(f"   Total chunks in collection: {rag.count()}")