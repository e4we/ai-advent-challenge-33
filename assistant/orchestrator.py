import asyncio
import logging

from assistant.llm import LLMService, OllamaError
from assistant.models import ChatResponse
from assistant.prompt import build_prompt
from assistant.rag import RAGService
from assistant.session import SessionManager
from config import LLM_NUM_CTX
from mcp_client.client import MCPClient

logger = logging.getLogger(__name__)


class Orchestrator:
    def __init__(
        self,
        rag: RAGService,
        llm: LLMService,
        mcp: MCPClient,
        sessions: SessionManager,
    ) -> None:
        self._rag = rag
        self._llm = llm
        self._mcp = mcp
        self._sessions = sessions

    async def handle_message(
        self,
        user_id: str,
        message: str,
        session_id: str | None = None,
    ) -> ChatResponse:
        # 1. Сессия
        if session_id is None:
            session_id = await self._sessions.create_session(user_id)
        history = await self._sessions.get_history(session_id)

        # 2. Параллельный сбор контекста (graceful degradation)
        rag_result, user_result, tickets_result = await asyncio.gather(
            self._rag.search(message),
            self._mcp.get_user(user_id),
            self._mcp.list_tickets(user_id=user_id),
            return_exceptions=True,
        )

        # 3. Обработка результатов (ошибки → дефолты)
        if isinstance(rag_result, BaseException):
            logger.warning("RAG search failed: %s", rag_result)
            rag_results = []
        else:
            rag_results = rag_result

        if isinstance(user_result, BaseException):
            logger.warning("MCP get_user failed: %s", user_result)
            user_profile = None
        else:
            user_profile = user_result

        if isinstance(tickets_result, BaseException):
            logger.warning("MCP list_tickets failed: %s", tickets_result)
            all_tickets = []
        else:
            all_tickets = tickets_result

        # 4. Фильтрация тикетов (только открытые)
        open_tickets = [
            t for t in all_tickets
            if t.get("status") in ("open", "in_progress")
        ]

        # 5. Сборка промпта
        messages = build_prompt(
            rag_results, user_profile, open_tickets, history, message,
            num_ctx=LLM_NUM_CTX,
        )

        # 6. Генерация ответа
        try:
            reply = await self._llm.generate(messages)
        except OllamaError:
            logger.exception("LLM generation failed")
            return ChatResponse(
                session_id=session_id,
                reply="Извините, произошла ошибка при генерации ответа. Попробуйте позже.",
                sources=[],
            )

        # 7. Сохранение в сессию (после успешной генерации)
        await self._sessions.add_message(session_id, "user", message)
        await self._sessions.add_message(session_id, "assistant", reply)

        # 8. Формирование sources
        sources = [
            f"{r.source} > {r.heading}" for r in rag_results
        ]

        return ChatResponse(
            session_id=session_id,
            reply=reply,
            sources=sources,
        )
