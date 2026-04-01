import asyncio
import hashlib
import logging
import re
from dataclasses import dataclass
from pathlib import Path

import chromadb
import httpx

logger = logging.getLogger(__name__)


@dataclass
class RAGResult:
    text: str
    source: str
    heading: str
    distance: float


class RAGService:
    def __init__(
        self,
        ollama_base_url: str,
        embed_model: str,
        chroma_path: str,
        collection_name: str,
    ) -> None:
        self._ollama_base_url = ollama_base_url
        self._embed_model = embed_model
        self._chroma_path = chroma_path
        self._collection_name = collection_name
        self._http_client = httpx.AsyncClient(
            timeout=httpx.Timeout(60.0, connect=5.0),
        )
        self._chroma_client = chromadb.PersistentClient(path=chroma_path)
        self._collection = self._chroma_client.get_or_create_collection(
            name=collection_name,
            metadata={"hnsw:space": "cosine"},
        )
        self._logger = logging.getLogger(__name__)

    async def load_documents(self, knowledge_dir: str | Path) -> int:
        knowledge_dir = Path(knowledge_dir)
        content_hash = self._compute_content_hash(knowledge_dir)
        hash_file = Path(self._chroma_path) / ".content_hash"

        if hash_file.exists() and self._collection.count() > 0:
            saved_hash = hash_file.read_text(encoding="utf-8").strip()
            if saved_hash == content_hash:
                count = self._collection.count()
                self._logger.info("Контент не изменился, пропуск загрузки (%d чанков)", count)
                return count

        self._chroma_client.delete_collection(self._collection_name)
        self._collection = self._chroma_client.get_or_create_collection(
            name=self._collection_name,
            metadata={"hnsw:space": "cosine"},
        )

        md_files = sorted(knowledge_dir.glob("*.md"))
        all_ids: list[str] = []
        all_documents: list[str] = []
        all_embeddings: list[list[float]] = []
        all_metadatas: list[dict] = []
        file_count = 0

        for md_file in md_files:
            chunks = self._parse_markdown(md_file)
            if not chunks:
                continue
            file_count += 1
            for chunk in chunks:
                text = chunk["text"]
                source = chunk["source"]
                heading = chunk["heading"]

                char_len = len(text)
                if char_len < 50:
                    self._logger.warning("Чанк слишком короткий (%d символов): %s > %s", char_len, source, heading)
                elif char_len > 1500:
                    self._logger.warning("Чанк слишком длинный (%d символов): %s > %s", char_len, source, heading)

                embedding = await self._get_embedding(text)
                chunk_id = self._generate_chunk_id(source, heading)

                all_ids.append(chunk_id)
                all_documents.append(text)
                all_embeddings.append(embedding)
                all_metadatas.append({"source": source, "heading": heading})

        if all_ids:
            await asyncio.to_thread(
                self._collection.add,
                ids=all_ids,
                documents=all_documents,
                embeddings=all_embeddings,
                metadatas=all_metadatas,
            )

        hash_file.parent.mkdir(parents=True, exist_ok=True)
        hash_file.write_text(content_hash, encoding="utf-8")

        count = self._collection.count()
        self._logger.info("Загружено %d чанков из %d файлов", count, file_count)
        return count

    async def search(self, query: str, n_results: int = 3, distance_threshold: float = 0.6) -> list[RAGResult]:
        query_embedding = await self._get_embedding(query)

        results = await asyncio.to_thread(
            self._collection.query,
            query_embeddings=[query_embedding],
            n_results=n_results,
        )

        rag_results: list[RAGResult] = []
        if not results["ids"] or not results["ids"][0]:
            return rag_results

        for i, doc_id in enumerate(results["ids"][0]):
            distance = results["distances"][0][i]
            if distance >= distance_threshold:
                continue
            rag_results.append(
                RAGResult(
                    text=results["documents"][0][i],
                    source=results["metadatas"][0][i]["source"],
                    heading=results["metadatas"][0][i]["heading"],
                    distance=distance,
                )
            )

        return rag_results

    async def force_reload(self, knowledge_dir: str | Path) -> int:
        hash_file = Path(self._chroma_path) / ".content_hash"
        if hash_file.exists():
            hash_file.unlink()

        self._chroma_client.delete_collection(self._collection_name)
        self._collection = self._chroma_client.get_or_create_collection(
            name=self._collection_name,
            metadata={"hnsw:space": "cosine"},
        )
        return await self.load_documents(knowledge_dir)

    async def close(self) -> None:
        await self._http_client.aclose()

    def _parse_markdown(self, file_path: Path) -> list[dict]:
        from config import ENCODING

        text = file_path.read_text(encoding=ENCODING)
        parts = re.split(r"^## ", text, flags=re.MULTILINE)

        chunks: list[dict] = []
        source = file_path.name

        for part in parts[1:]:
            lines = part.strip().split("\n", 1)
            heading = lines[0].strip()
            body = lines[1].strip() if len(lines) > 1 else ""

            if not body:
                continue

            full_text = f"{heading}\n\n{body}"
            chunks.append({
                "text": full_text,
                "source": source,
                "heading": heading,
            })

        return chunks

    async def _get_embedding(self, text: str) -> list[float]:
        url = f"{self._ollama_base_url}/api/embed"
        payload = {"model": self._embed_model, "input": text}

        try:
            response = await self._http_client.post(url, json=payload)
        except httpx.ConnectError:
            raise RuntimeError(f"Ollama не доступна по {self._ollama_base_url}")
        except httpx.TimeoutException:
            raise RuntimeError("Таймаут при генерации эмбеддинга (модель загружается?)")

        if response.status_code == 404:
            raise RuntimeError(
                f"Модель {self._embed_model} не найдена. Выполните: ollama pull {self._embed_model}"
            )
        if response.status_code in (500, 502, 503):
            raise RuntimeError(f"Ошибка Ollama при генерации эмбеддинга (HTTP {response.status_code})")
        response.raise_for_status()

        data = response.json()
        if "embeddings" not in data:
            raise RuntimeError("Неожиданный формат ответа Ollama")

        return data["embeddings"][0]

    def _generate_chunk_id(self, source: str, heading: str) -> str:
        return f"{source}::{heading}"

    def _compute_content_hash(self, knowledge_dir: Path) -> str:
        from config import ENCODING

        hasher = hashlib.sha256()
        for md_file in sorted(knowledge_dir.glob("*.md")):
            content = md_file.read_text(encoding=ENCODING)
            hasher.update(content.encode("utf-8"))
        return hasher.hexdigest()
