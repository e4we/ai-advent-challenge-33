import asyncio
import json
import logging
import os
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path

from assistant.prompt import ChatMessage
from config import ENCODING

logger = logging.getLogger(__name__)


# Менеджер сессий: хранит историю чата в JSON-файлах.
# Каждая сессия — отдельный файл {session_id}.json в sessions_dir.
class SessionManager:
    def __init__(self, sessions_dir: Path) -> None:
        self._sessions_dir = Path(sessions_dir)
        self._sessions_dir.mkdir(parents=True, exist_ok=True)

    async def create_session(self, user_id: str) -> str:
        # .hex даёт строку без дефисов — удобнее для имён файлов
        session_id = uuid.uuid4().hex
        data = {
            "session_id": session_id,
            "user_id": user_id,
            "created_at": datetime.now(UTC).isoformat(),
            "messages": [],
        }
        # asyncio.to_thread — оборачиваем синхронный файловый I/O,
        # чтобы не блокировать event loop asyncio
        await asyncio.to_thread(self._write_session, session_id, data)
        logger.info("Создана сессия %s для пользователя %s", session_id, user_id)
        return session_id

    async def get_session(self, session_id: str) -> dict | None:
        return await asyncio.to_thread(self._read_session, session_id)

    async def get_history(self, session_id: str) -> list[ChatMessage]:
        session = await self.get_session(session_id)
        if session is None:
            return []
        return [
            ChatMessage(role=m["role"], content=m["content"])
            for m in session.get("messages", [])
            if m.get("role") in ("user", "assistant")
        ]

    async def add_message(self, session_id: str, role: str, content: str) -> None:
        await asyncio.to_thread(self._sync_add_message, session_id, role, content)

    async def get_user_id(self, session_id: str) -> str | None:
        session = await self.get_session(session_id)
        return session["user_id"] if session else None

    def _read_session(self, session_id: str) -> dict | None:
        path = self._sessions_dir / f"{session_id}.json"
        if not path.exists():
            return None
        with open(path, encoding=ENCODING) as f:
            return json.load(f)

    # Паттерн атомарной записи: пишем во временный файл, затем
    # os.replace атомарно подменяет целевой файл.
    # Если процесс упадёт посередине — целевой файл останется целым.
    def _write_session(self, session_id: str, data: dict) -> None:
        path = self._sessions_dir / f"{session_id}.json"
        fd, tmp_path = tempfile.mkstemp(
            dir=self._sessions_dir, suffix=".tmp"
        )
        try:
            with os.fdopen(fd, "w", encoding=ENCODING) as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            os.replace(tmp_path, path)
        except BaseException:
            # BaseException (а не Exception) — чтобы удалить temp-файл
            # даже при KeyboardInterrupt или SystemExit
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
            raise

    # Весь цикл чтение → изменение → запись выполняется синхронно
    # в одном потоке, чтобы избежать гонки данных
    def _sync_add_message(self, session_id: str, role: str, content: str) -> None:
        data = self._read_session(session_id)
        if data is None:
            logger.warning("Сессия %s не найдена при добавлении сообщения", session_id)
            return
        data["messages"].append({
            "role": role,
            "content": content,
            "timestamp": datetime.now(UTC).isoformat(),
        })
        self._write_session(session_id, data)
