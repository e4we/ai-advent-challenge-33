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


# RAG (Retrieval-Augmented Generation) — паттерн, при котором перед генерацией ответа
# LLM получает релевантные фрагменты из базы знаний. Это позволяет модели отвечать
# на основе актуальных данных, а не только обучающей выборки.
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
        # PersistentClient сохраняет данные на диск — переживает перезапуск приложения
        self._chroma_client = chromadb.PersistentClient(path=chroma_path)
        # cosine — стандартная метрика семантического сходства текстов:
        # 0 = идентичны, 1 = ничего общего
        self._collection = self._chroma_client.get_or_create_collection(
            name=collection_name,
            metadata={"hnsw:space": "cosine"},
        )
        self._logger = logging.getLogger(__name__)

    async def load_documents(self, knowledge_dir: str | Path) -> int:
        knowledge_dir = Path(knowledge_dir)

        # Кэширование через SHA-256 хэш содержимого всех .md файлов:
        # если контент не изменился — пропускаем дорогую re-индексацию
        content_hash = self._compute_content_hash(knowledge_dir)
        hash_file = Path(self._chroma_path) / ".content_hash"

        if hash_file.exists() and self._collection.count() > 0:
            saved_hash = hash_file.read_text(encoding="utf-8").strip()
            if saved_hash == content_hash:
                count = self._collection.count()
                self._logger.info("Контент не изменился, пропуск загрузки (%d чанков)", count)
                return count

        # Контент изменился — пересоздаём коллекцию с нуля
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

                # Контроль качества чанков: слишком короткие — неинформативны,
                # слишком длинные — ухудшают точность поиска
                char_len = len(text)
                if char_len < 50:
                    self._logger.warning("Чанк слишком короткий (%d символов): %s > %s", char_len, source, heading)
                elif char_len > 1500:
                    self._logger.warning("Чанк слишком длинный (%d символов): %s > %s", char_len, source, heading)

                # Получаем числовое представление (embedding) текста через Ollama
                embedding = await self._get_embedding(text)
                chunk_id = self._generate_chunk_id(source, heading)

                all_ids.append(chunk_id)
                all_documents.append(text)
                all_embeddings.append(embedding)
                all_metadatas.append({"source": source, "heading": heading})

        if all_ids:
            # ChromaDB — синхронная библиотека, оборачиваем в to_thread,
            # чтобы не блокировать event loop
            await asyncio.to_thread(
                self._collection.add,
                ids=all_ids,
                documents=all_documents,
                embeddings=all_embeddings,
                metadatas=all_metadatas,
            )

        # Сохраняем хэш после успешной загрузки — при следующем запуске
        # можно будет пропустить индексацию
        hash_file.parent.mkdir(parents=True, exist_ok=True)
        hash_file.write_text(content_hash, encoding="utf-8")

        count = self._collection.count()
        self._logger.info("Загружено %d чанков из %d файлов", count, file_count)
        return count

    async def search(self, query: str, n_results: int = 3, distance_threshold: float = 0.6) -> list[RAGResult]:
        # Превращаем текст запроса в embedding тем же способом, что и документы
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
            # Порог расстояния отсекает нерелевантные результаты:
            # cosine distance < 0.6 считается «достаточно похоже»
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
        # Удаляем файл хэша, чтобы обойти кэширование в load_documents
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
        # Разбиваем по заголовкам ## (второй уровень) — каждый chunk = один раздел.
        # Это сохраняет семантическую целостность: один раздел = одна тема.
        parts = re.split(r"^## ", text, flags=re.MULTILINE)

        chunks: list[dict] = []
        source = file_path.name

        # parts[1:] — пропускаем текст до первого ## (обычно заголовок файла,
        # без содержательного текста)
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

        # sorted() гарантирует детерминированный порядок файлов —
        # хэш не изменится, если содержимое файлов осталось прежним
        hasher = hashlib.sha256()
        for md_file in sorted(knowledge_dir.glob("*.md")):
            content = md_file.read_text(encoding=ENCODING)
            hasher.update(content.encode("utf-8"))
        return hasher.hexdigest()
