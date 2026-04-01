# Этап 4: Оркестратор и MCP-клиент

## Общее описание

MCP-клиент для взаимодействия с MCP-сервером через stdio и центральный класс Orchestrator, который связывает RAG, MCP и LLM в единый pipeline обработки запроса. Включает персистентное хранение сессий и Pydantic-модели для API.

## Что создаём

### Файлы
- `mcp_client/__init__.py` — пустой
- `mcp_client/client.py` — класс MCPClient (async, AsyncExitStack, stdio)
- `assistant/orchestrator.py` — класс Orchestrator (главная логика)
- `assistant/session.py` — класс SessionManager (персистентные сессии, async через to_thread)
- `assistant/models.py` — Pydantic-модели ChatRequest, ChatResponse (общие для orchestrator и API)

### Зависимости
- `mcp` (Python SDK, клиентская часть)
- `pydantic` (уже есть через FastAPI)
- Этапы 1, 2, 3 (MCP-сервер, RAGService, LLMService, build_prompt)

---

## Подробный план реализации

### 1. assistant/models.py — Pydantic-модели

Общие модели для orchestrator и FastAPI API (этап 5).

```
from pydantic import BaseModel

class ChatRequest(BaseModel):
    user_id: str
    session_id: str | None = None
    message: str

class ChatResponse(BaseModel):
    session_id: str
    reply: str
    sources: list[str]    # ["billing.md > Обзор тарифов", ...]
```

Определены в отдельном файле — используются и в orchestrator, и в routes_chat (без циклических импортов).

---

### 2. mcp_client/client.py — MCPClient

Async-клиент для взаимодействия с MCP-сервером через stdio transport.

```
class MCPClient:
    __init__(self, server_cmd: list[str])
        - server_cmd: команда запуска (config.MCP_SERVER_CMD)
        - self._exit_stack: AsyncExitStack | None = None
        - self._session: ClientSession | None = None
        - logging.getLogger(__name__)

    async connect(self)
        - self._exit_stack = AsyncExitStack()
        - try:
            - read, write = await _exit_stack.enter_async_context(
                  stdio_client(StdioServerParameters(
                      command=server_cmd[0], args=server_cmd[1:]
                  ))
              )
            - self._session = await _exit_stack.enter_async_context(
                  ClientSession(read, write)
              )
            - await self._session.initialize()
            - Логирует: список доступных tools
          except Exception:
            - await self._exit_stack.aclose()  # чистим при ошибке
            - self._exit_stack = None
            - raise

    async call_tool(self, tool_name: str, arguments: dict) -> str
        - Фильтрует None из arguments: {k: v for k, v in arguments.items() if v is not None}
        - result = await self._session.call_tool(tool_name, filtered_args)
        - Проверяет result.content не пустой:
            - Если not result.content → raise MCPError("MCP server returned empty content")
        - Проверяет result.isError:
            - Если True → raise MCPError(result.content[0].text)
        - Извлекает текст: result.content[0].text
        - Возвращает строку

    async get_user(self, user_id: str) -> dict | None
        - try:
            - text = await self.call_tool("get_user", {"user_id": user_id})
            - return json.loads(text)
          except MCPError:
            - return None  # пользователь не найден или ошибка сервера
          except json.JSONDecodeError:
            - logger.warning(f"Невалидный JSON от get_user: {text[:200]}")
            - return None

    async list_users(self, filter_status: str | None = None) -> list[dict]
        - try:
            - text = await self.call_tool("list_users", {"filter_status": filter_status})
            - return json.loads(text)
          except (MCPError, json.JSONDecodeError):
            - logger.warning("Ошибка при получении пользователей")
            - return []

    async list_tickets(self, user_id: str | None = None, status: str | None = None) -> list[dict]
        - try:
            - text = await self.call_tool("list_tickets", {"user_id": user_id, "status": status})
            - return json.loads(text)
          except (MCPError, json.JSONDecodeError):
            - logger.warning("Ошибка при получении тикетов")
            - return []

    async close(self)
        - if self._exit_stack is not None:
            - await self._exit_stack.aclose()
            - self._exit_stack = None

    async __aenter__(self) -> Self
        - await self.connect()
        - return self

    async __aexit__(self, *args)
        - await self.close()
```

**MCP SDK импорты**:
```
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
```

**Кастомное исключение**:
```
class MCPError(Exception): ...
```

**Ключевые решения**:
- **AsyncExitStack** — корректный lifecycle для вложенных context managers
- **try/except в connect()** — при ошибке initialize() чистим exit_stack
- **result.isError** — проверка ошибок MCP-протокола (не парсинг строк)
- **result.content[0].text** — корректное извлечение текста из MCP SDK (с предварительной проверкой на пустой content)
- **Фильтрация None из arguments** — FastMCP может не принять null для optional
- **json.JSONDecodeError** обрабатывается в обёртках
- **Guard в close()** — защита от двойного закрытия

---

### 3. assistant/session.py — SessionManager

Персистентное хранение сессий в JSON-файлах. Файловый I/O через `asyncio.to_thread()` чтобы не блокировать event loop.

```
class SessionManager:
    __init__(self, sessions_dir: Path)
        - Создаёт sessions_dir если не существует
        - logging.getLogger(__name__)

    async create_session(self, user_id: str) -> str
        - Генерирует session_id (uuid4 hex)
        - await asyncio.to_thread(self._write_session, session_id, {
              "session_id": session_id,
              "user_id": user_id,
              "created_at": datetime.now(UTC).isoformat(),
              "messages": []
          })
        - Возвращает session_id

    async get_session(self, session_id: str) -> dict | None
        - return await asyncio.to_thread(self._read_session, session_id)

    async get_history(self, session_id: str) -> list[ChatMessage]
        - session = await self.get_session(session_id)
        - Если None → пустой список
        - Конвертирует messages в list[ChatMessage] (role + content, без timestamp)

    async add_message(self, session_id: str, role: str, content: str)
        - await asyncio.to_thread(self._sync_add_message, session_id, role, content)

    async get_user_id(self, session_id: str) -> str | None
        - session = await self.get_session(session_id)
        - return session["user_id"] if session else None

    # Синхронные внутренние методы (вызываются через to_thread)

    _read_session(self, session_id: str) -> dict | None
        - path = self._sessions_dir / f"{session_id}.json"
        - Если не существует → None
        - with open(path, encoding=config.ENCODING) as f:
              return json.load(f)

    _write_session(self, session_id: str, data: dict)
        - Атомарная запись: temp file + os.replace()
        - encoding=config.ENCODING, ensure_ascii=False

    _sync_add_message(self, session_id: str, role: str, content: str)
        - Читает сессию
        - Добавляет {"role": role, "content": content, "timestamp": now().isoformat()}
        - Атомарно перезаписывает
```

**Ключевые решения**:
- **asyncio.to_thread()** — sync файловый I/O не блокирует event loop
- Один файл на сессию — простая изоляция
- UUID4 hex — уникальность
- Атомарная запись (temp + os.replace)
- encoding="utf-8" везде

---

### 4. assistant/orchestrator.py — Orchestrator

Центральный класс, связывающий все компоненты.

```
class Orchestrator:
    __init__(self, rag: RAGService, llm: LLMService, mcp: MCPClient, sessions: SessionManager)
        - Принимает готовые экземпляры (DI)
        - logging.getLogger(__name__)

    async handle_message(self, user_id: str, message: str, session_id: str | None = None) -> ChatResponse

        # 1. Сессия
        if session_id is None:
            session_id = await self.sessions.create_session(user_id)
        history = await self.sessions.get_history(session_id)

        # 2. Параллельный сбор контекста (graceful degradation)
        rag_result, user_result, tickets_result = await asyncio.gather(
            self.rag.search(message),
            self.mcp.get_user(user_id),
            self.mcp.list_tickets(user_id=user_id),
            return_exceptions=True,
        )

        # 3. Обработка результатов (ошибки → дефолты)
        rag_results = rag_result if not isinstance(rag_result, BaseException) else []
        user_profile = user_result if not isinstance(user_result, BaseException) else None
        all_tickets = tickets_result if not isinstance(tickets_result, BaseException) else []

        # Логирование ошибок
        if isinstance(rag_result, BaseException):
            logger.warning(f"RAG search failed: {rag_result}")
        if isinstance(user_result, BaseException):
            logger.warning(f"MCP get_user failed: {user_result}")
        if isinstance(tickets_result, BaseException):
            logger.warning(f"MCP list_tickets failed: {tickets_result}")

        # 4. Фильтрация тикетов (бизнес-логика здесь)
        open_tickets = [t for t in all_tickets if t.get("status") in ("open", "in_progress")]

        # 5. Сборка промпта
        messages = build_prompt(rag_results, user_profile, open_tickets, history, message)

        # 6. Генерация ответа
        try:
            reply = await self.llm.generate(messages)
        except OllamaError:
            logger.exception("LLM generation failed")
            return ChatResponse(
                session_id=session_id,
                reply="Извините, произошла ошибка при генерации ответа. Попробуйте позже.",
                sources=[]
            )

        # 7. Сохранение в сессию (после успешной генерации)
        await self.sessions.add_message(session_id, "user", message)
        await self.sessions.add_message(session_id, "assistant", reply)

        # 8. Формирование sources
        sources = [f"{r.source} > {r.heading}" for r in rag_results] if not isinstance(rag_result, BaseException) else []

        return ChatResponse(session_id=session_id, reply=reply, sources=sources)
```

**Ключевые решения**:
- **asyncio.gather + return_exceptions=True** — graceful degradation без вложенных try/except
- **Фильтрация тикетов в orchestrator** — не в prompt.py (single responsibility)
- **Сохранение ПОСЛЕ генерации** — битая пара не сохраняется при ошибке LLM
- **Только LLM-ошибка критична** — RAG/MCP ошибки → продолжаем без контекста
- **DI через __init__** — легко тестировать с моками

---

### 5. Порядок реализации

1. **assistant/models.py** — Pydantic-модели (независим)
2. **assistant/session.py** — SessionManager (независим)
3. **mcp_client/client.py** — MCPClient (зависит от MCP-сервера, этап 1)
4. **assistant/orchestrator.py** — Orchestrator (зависит от всех)
5. **Тестирование** — полный pipeline

### 6. Тестирование

```python
import asyncio
from config import *
from assistant.rag import RAGService
from assistant.llm import LLMService
from assistant.orchestrator import Orchestrator
from assistant.session import SessionManager
from mcp_client.client import MCPClient

async def main():
    rag = RAGService(OLLAMA_BASE_URL, EMBED_MODEL, str(CHROMA_PATH), CHROMA_COLLECTION)
    await rag.load_documents(KNOWLEDGE_DIR)

    async with LLMService(OLLAMA_BASE_URL, LLM_MODEL, LLM_TEMPERATURE, LLM_NUM_CTX) as llm:
        async with MCPClient(MCP_SERVER_CMD) as mcp:
            sessions = SessionManager(SESSIONS_DIR)
            orchestrator = Orchestrator(rag, llm, mcp, sessions)

            # Тест 1: новая сессия
            resp1 = await orchestrator.handle_message("usr_001", "Какие тарифы есть?")
            print(f"Session: {resp1.session_id}")
            print(f"Reply: {resp1.reply}")
            print(f"Sources: {resp1.sources}")

            # Тест 2: продолжение сессии (должен видеть историю)
            resp2 = await orchestrator.handle_message("usr_001", "А что с моим экспортом?", resp1.session_id)
            print(f"Reply: {resp2.reply}")
            # Должен упомянуть tkt_001

            # Тест 3: пользователь на free тарифе
            resp3 = await orchestrator.handle_message("usr_003", "Как перейти на Pro?")
            print(f"Reply: {resp3.reply}")

            # Тест 4: несуществующий пользователь (graceful degradation)
            resp4 = await orchestrator.handle_message("usr_999", "Привет")
            print(f"Reply: {resp4.reply}")  # ответ без CRM-контекста

    await rag.close()

asyncio.run(main())
```

**Что проверяем**:
- MCPClient подключается и вызывает tools через result.content[0].text
- asyncio.gather параллельно собирает RAG + MCP
- return_exceptions=True — graceful degradation работает
- Сессии создаются/сохраняются в JSON (asyncio.to_thread)
- История передаётся в промпт
- sources содержит названия из RAG
- Несуществующий пользователь → ответ без CRM
- ChatResponse — Pydantic модель

---

## Учтённые замечания из ревью

1. ~~result.content — список~~ → result.content[0].text + проверка result.isError + проверка пустого content
2. ~~gather теряет результаты~~ → return_exceptions=True, isinstance-проверки
3. ~~connect() не чистит exit_stack~~ → try/except + aclose() при ошибке
4. ~~ChatResponse dataclass~~ → Pydantic BaseModel (для FastAPI)
5. ~~SessionManager sync I/O~~ → asyncio.to_thread() для файловых операций
6. ~~Парсинг "не найден" хрупкий~~ → result.isError
7. ~~json.loads без try/except~~ → обработка JSONDecodeError в обёртках
8. ~~None-аргументы~~ → фильтрация {k:v for ... if v is not None}
9. ~~Модели в отдельный файл~~ → assistant/models.py
10. ~~_read_session без context manager~~ → with open(...) as f: json.load(f)
11. ~~Не проверяет пустой result.content~~ → проверка not result.content → MCPError

---

## Резюме

**Что получим**: центральный модуль, связывающий RAG + MCP + LLM в единый pipeline с персистентными сессиями, graceful degradation и Pydantic-моделями.

**Критерии успеха**:
- MCPClient (async, AsyncExitStack) запускает сервер, корректно извлекает результаты (content[0].text, isError)
- Orchestrator.handle_message — gather(RAG+MCP) с return_exceptions=True
- Graceful degradation: MCP/RAG ошибки → без контекста, LLM ошибка → сообщение пользователю
- SessionManager через asyncio.to_thread(), атомарная запись
- Pydantic ChatResponse/ChatRequest для совместимости с FastAPI
- DI через __init__ — тестируемость с моками
