"""Chroma-backed chunk store. The only module that imports chromadb."""

from __future__ import annotations

import os
from typing import Callable, Sequence

import chromadb
from chromadb.config import Settings

from .chunks import Chunk
from .errors import IngestError, StoreError

COLLECTION = "uw_knowledge"
DEFAULT_EMBEDDER_NAME = "chroma-default"
_NAME_KEY = "embedder_name"


def _matches(chunk: Chunk, degree: str | None) -> bool:
    return degree is None or degree in chunk.degrees or "all" in chunk.degrees


class ChunkStore:
    def __init__(
        self,
        path: str | os.PathLike,
        embed: Callable[[list[str]], list[list[float]]] | None = None,
        embedder_name: str | None = None,
    ):
        if embed is None:
            if embedder_name is None:
                embedder_name = DEFAULT_EMBEDDER_NAME
            elif not isinstance(embedder_name, str) or not embedder_name:
                raise ValueError("embedder_name must be a non-empty str")
        elif not isinstance(embedder_name, str) or not embedder_name:
            raise ValueError("embedder_name is required when embed is given")
        self._embed = embed
        self._embedder_name = embedder_name
        self._default_ef = None
        self._client = chromadb.PersistentClient(
            path=str(path), settings=Settings(anonymized_telemetry=False)
        )
        existing = {c if isinstance(c, str) else c.name for c in self._client.list_collections()}
        if COLLECTION in existing:
            col = self._client.get_collection(COLLECTION, embedding_function=None)
            recorded = (col.metadata or {}).get(_NAME_KEY)
            if recorded != embedder_name:
                raise StoreError(
                    f"embedder mismatch: store was built with {recorded!r}, "
                    f"but opened with {embedder_name!r}"
                )
            self._col = col
        else:
            self._col = self._create()

    def _create(self):
        return self._client.create_collection(
            COLLECTION,
            metadata={"hnsw:space": "cosine", _NAME_KEY: self._embedder_name},
            embedding_function=None,
        )

    @property
    def embedder_name(self) -> str:
        return self._embedder_name

    def _embed_texts(self, texts: list[str]) -> list[list[float]]:
        if self._embed is not None:
            vecs = self._embed(list(texts))
        else:
            if self._default_ef is None:
                from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

                self._default_ef = DefaultEmbeddingFunction()
            vecs = self._default_ef(list(texts))
        return [[float(x) for x in v] for v in vecs]

    def reset(self) -> None:
        self._client.delete_collection(COLLECTION)
        self._col = self._create()

    def add(self, chunks: Sequence[Chunk]) -> None:
        chunks = list(chunks)
        if not chunks:
            return
        seen = set()
        for c in chunks:
            if c.id in seen:
                raise IngestError(f"duplicate chunk id in input: {c.id}")
            seen.add(c.id)
        present = self._col.get(ids=[c.id for c in chunks], include=[])["ids"]
        if present:
            raise IngestError(f"chunk id already in store: {sorted(present)[0]}")
        embeddings = self._embed_texts([c.text for c in chunks])
        metas = [
            {
                "title": c.title,
                "source": c.source,
                "type": c.type,
                "degrees": ",".join(c.degrees),
                "has_course_id": c.course_id is not None,
                "course_id": c.course_id if c.course_id is not None else "",
            }
            for c in chunks
        ]
        self._col.add(
            ids=[c.id for c in chunks],
            documents=[c.text for c in chunks],
            embeddings=embeddings,
            metadatas=metas,
        )

    def count(self) -> int:
        return self._col.count()

    @staticmethod
    def _rebuild(cid: str, text: str, meta: dict) -> Chunk:
        degrees = tuple(d for d in meta["degrees"].split(",") if d)
        return Chunk(
            id=cid,
            text=text,
            title=meta["title"],
            source=meta["source"],
            type=meta["type"],
            degrees=degrees,
            course_id=meta["course_id"] if meta["has_course_id"] else None,
        )

    def get(self, chunk_id: str) -> Chunk | None:
        r = self._col.get(ids=[chunk_id], include=["documents", "metadatas"])
        if not r["ids"]:
            return None
        return self._rebuild(r["ids"][0], r["documents"][0], r["metadatas"][0])

    def all_chunks(self, degree: str | None = None) -> list[Chunk]:
        r = self._col.get(include=["documents", "metadatas"])
        chunks = [
            self._rebuild(i, d, m) for i, d, m in zip(r["ids"], r["documents"], r["metadatas"])
        ]
        chunks = [c for c in chunks if _matches(c, degree)]
        chunks.sort(key=lambda c: c.id)
        return chunks

    def semantic_search(
        self, query: str, k: int, degree: str | None = None
    ) -> list[tuple[str, float]]:
        if not isinstance(k, int) or isinstance(k, bool) or k < 1:
            raise ValueError("k must be an int >= 1")
        if not isinstance(query, str) or not query.strip():
            raise ValueError("query must be a non-empty string")
        n = self._col.count()
        if n == 0:
            return []
        qv = self._embed_texts([query])[0]
        r = self._col.query(
            query_embeddings=[qv], n_results=n, include=["distances", "metadatas"]
        )
        results = []
        for cid, dist, meta in zip(r["ids"][0], r["distances"][0], r["metadatas"][0]):
            degs = tuple(d for d in meta["degrees"].split(",") if d)
            if degree is None or degree in degs or "all" in degs:
                results.append((cid, 1.0 - float(dist)))
        results.sort(key=lambda t: (-t[1], t[0]))
        return results[:k]
