"""Unit tests for src/rag.py — Step 4.

These tests use a fake embedding function so they run WITHOUT
downloading any model. The real model is exercised only via
`python -m src.rag` (manual, end-to-end).
"""
from __future__ import annotations

import hashlib
import shutil
import tempfile
import unittest
from pathlib import Path

from chromadb.api.types import Documents, EmbeddingFunction, Embeddings

from src.rag import RAGSystem, _chunk_text


class FakeEmbedder(EmbeddingFunction):
    """Deterministic 16-dim embedder. No external deps."""

    def __call__(self, input: Documents) -> Embeddings:
        out = []
        for doc in input:
            h = hashlib.sha256(doc.encode("utf-8")).digest()
            out.append([b / 255.0 for b in h[:16]])
        return out


class TestChunking(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(_chunk_text("", 100, 20), [])

    def test_short_text_single_chunk(self):
        self.assertEqual(_chunk_text("hello", 100, 20), ["hello"])

    def test_long_text_splits(self):
        text = "a" * 250
        chunks = _chunk_text(text, 100, 20)
        self.assertEqual(len(chunks), 3)
        self.assertEqual(chunks[0], "a" * 100)
        self.assertEqual(chunks[1], "a" * 100)
        self.assertEqual(chunks[2], "a" * 50)

    def test_overlap_is_respected(self):
        # distinct chars make overlap visible
        text = "".join(chr(0x400 + i) for i in range(200))
        chunks = _chunk_text(text, 100, 20)
        self.assertGreaterEqual(len(chunks), 2)
        # last 20 of chunk 0 should appear in first 20 of chunk 1
        self.assertEqual(chunks[0][-20:], chunks[1][:20])


class TestRAGSystem(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ragtest_")
        self.rag = RAGSystem(
            persist_dir=self.tmp,
            collection_name="test_coll",
            embedding_function=FakeEmbedder(),
            chunk_size=80,
            chunk_overlap=10,
        )

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write(self, name: str, text: str) -> Path:
        p = Path(self.tmp) / name
        p.write_text(text, encoding="utf-8")
        return p

    def test_empty_initially(self):
        self.assertTrue(self.rag.is_empty())
        self.assertEqual(self.rag.search("anything", top_k=3), [])

    def test_index_and_count(self):
        f1 = self._write("a.txt", "سیاست استرداد قبل از ۴۸ ساعت")
        f2 = self._write("b.txt", "رزرو بلیت با کد ملی ۱۰ رقمی")
        n = self.rag.index_files([f1, f2])
        self.assertGreater(n, 0)
        self.assertFalse(self.rag.is_empty())
        self.assertEqual(self.rag.count(), n)

    def test_search_returns_results(self):
        f1 = self._write("refund.txt", "قبل از ۴۸ ساعت ۹۰ درصد استرداد")
        f2 = self._write("booking.txt", "رزرو با کد ملی ۱۰ رقمی")
        self.rag.index_files([f1, f2])

        hits = self.rag.search("استرداد", top_k=3)
        self.assertTrue(len(hits) > 0)
        sources = {h["source"] for h in hits}
        self.assertTrue(sources.issubset({"refund.txt", "booking.txt"}))
        for h in hits:
            self.assertIn("text", h)
            self.assertIn("source", h)
            self.assertIn("score", h)

    def test_idempotent_index(self):
        f1 = self._write("a.txt", "test content for idempotency")
        n1 = self.rag.index_files([f1])
        self.assertGreater(n1, 0)
        # second call without force → 0, collection unchanged
        n2 = self.rag.index_files([f1])
        self.assertEqual(n2, 0)
        self.assertEqual(self.rag.count(), n1)

    def test_force_reindex(self):
        f1 = self._write("a.txt", "first version of content")
        self.rag.index_files([f1])
        before = self.rag.count()

        f1.write_text("second version of content", encoding="utf-8")
        self.rag.index_files([f1], force=True)
        after = self.rag.count()
        self.assertGreater(after, 0)
        # count should not have grown by *adding* duplicates
        self.assertEqual(after, before)

    def test_missing_file_is_ignored(self):
        missing = Path(self.tmp) / "nope.txt"
        good = self._write("good.txt", "some content")
        n = self.rag.index_files([missing, good])
        self.assertGreater(n, 0)

    def test_persian_roundtrip(self):
        f = self._write("fa.txt", "سیاست استرداد ۵۰ درصد بین ۲۴ تا ۴۸ ساعت")
        self.rag.index_files([f])
        hits = self.rag.search("استرداد ۲۴ ساعت", top_k=2)
        self.assertTrue(any("استرداد" in h["text"] for h in hits))


if __name__ == "__main__":
    unittest.main(verbosity=2)