# Этап 5: FastAPI и REST API

## Общее описание

Точка входа приложения (FastAPI), lifespan-инициализация через AsyncExitStack (корректный cleanup при ошибках), REST-роутеры с Depends-типизацией, global exception handler, CORS, health endpoint, отдача статики.

## Что создаём

### Файлы
- `api/__init__.py` — пустой
- `api/dependencies.py` — Depends-функции для типизированного доступа к сервисам
- `main.py` — FastAPI-приложение, lifespan (AsyncExitStack), роутеры, CORS, exception handler
- `api/routes_chat.py` — POST /api/chat, GET /api/chat/history/{session_id}
- `api/routes_users.py` — GET /api/users
- `requirements.txt` — зависимости проекта

### Зависимости
- `fastapi`, `uvicorn[standard]`
- Этап 4 (Orchestrator, все сервисы)

---

## Подробный план реализации

### 1. main.py — точка входа

```
from contextlib import asynccontextmanager, AsyncExitStack
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

@asynccontextmanager
async def lifespan(app: FastAPI):
    async with AsyncExitStack() as stack:
        # 1. Проверка Ollama
        async with httpx.AsyncClient(timeout=5.0) as client:
            try:
                resp = await client.get(f"{OLLAMA_BASE_URL}/api/tags")
                models = [m["name"] for m in resp.json().get("models", [])]
                # Нормализация: "llama3.2:latest" → совпадает с "llama3.2"
                if not any(m.split(":")[0] == LLM_MODEL.split(":")[0] for m in models):
                    logger.warning(f"Модель {LLM_MODEL} не найдена в Ollama")
                if not any(m.split(":")[0] == EMBED_MODEL.split(":")[0] for m in models):
                    logger.warning(f"Модель {EMBED_MODEL} не найдена в Ollama")
            except httpx.ConnectError:
                logger.error(f"Ollama не доступна по {OLLAMA_BASE_URL}")
                raise

        # 2. RAGService
        rag = RAGService(OLLAMA_BASE_URL, EMBED_MODEL, str(CHROMA_PATH), CHROMA_COLLECTION)
        await rag.load_documents(KNOWLEDGE_DIR)
        stack.push_async_callback(rag.close)

        # 3. LLMService
        llm = LLMService(OLLAMA_BASE_URL, LLM_MODEL, LLM_TEMPERATURE, LLM_NUM_CTX)
        stack.push_async_callback(llm.close)

        # 4. MCPClient
        mcp = MCPClient(MCP_SERVER_CMD)
        await mcp.connect()
        stack.push_async_callback(mcp.close)

        # 5. SessionManager
        sessions = SessionManager(SESSIONS_DIR)

        # 6. Orchestrator
        orchestrator = Orchestrator(rag, llm, mcp, sessions)

        # 7. Сохранение в app.state
        app.state.orchestrator = orchestrator
        app.state.mcp = mcp
        app.state.sessions = sessions

        logger.info("Все компоненты инициализированы")
        yield
    # AsyncExitStack закроет всё в обратном порядке,
    # в том числе при ошибке в startup

app = FastAPI(title="CloudPlan Support Assistant", lifespan=lifespan)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # для локальной разработки
    allow_methods=["*"],
    allow_headers=["*"],
)

# Global exception handler (НЕ перехватывает HTTPException — иначе все 400/404 станут 500)
@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    if isinstance(exc, HTTPException):
        raise exc
    logger.exception("Unhandled exception")
    return JSONResponse(
        status_code=500,
        content={"detail": "Внутренняя ошибка сервера"}
    )

# Health
@app.get("/health")
async def health():
    return {"status": "ok"}

# Роутеры
app.include_router(chat_router, prefix="/api")
app.include_router(users_router, prefix="/api")

# Веб-интерфейс
@app.get("/")
async def index():
    return FileResponse(BASE_DIR / "web" / "index.html")
```

**Ключевые решения**:
- **AsyncExitStack** — при ошибке на любом шаге startup, все уже созданные ресурсы корректно закрываются (push_async_callback)
- **Global exception handler** — ловит неожиданные исключения, возвращает 500 с JSON; пропускает HTTPException чтобы не ломать 400/404
- **app.state.sessions отдельно** — не через orchestrator.sessions
- **GET /health** — базовый health check
- **Порядок shutdown** — автоматически LIFO через AsyncExitStack (MCP → LLM → RAG)

---

### 2. api/dependencies.py — типизированный доступ к сервисам

```
from fastapi import Request

def get_orchestrator(request: Request) -> Orchestrator:
    return request.app.state.orchestrator

def get_mcp(request: Request) -> MCPClient:
    return request.app.state.mcp

def get_sessions(request: Request) -> SessionManager:
    return request.app.state.sessions
```

Используются в роутерах через `Depends()` — типобезопасность, автодополнение IDE, легко мокать в тестах.

---

### 3. api/routes_chat.py — чат

```
from fastapi import APIRouter, Depends, HTTPException

router = APIRouter(tags=["chat"])

@router.post("/chat", response_model=ChatResponse)
async def chat(
    body: ChatRequest,
    orchestrator: Orchestrator = Depends(get_orchestrator),
):
    """Отправить сообщение ассистенту"""
    if not body.message.strip():
        raise HTTPException(status_code=400, detail="Сообщение не может быть пустым")

    response = await orchestrator.handle_message(
        user_id=body.user_id,
        message=body.message.strip(),
        session_id=body.session_id,
    )
    return response

@router.get("/chat/history/{session_id}", response_model=SessionHistory)
async def get_history(
    session_id: str,
    sessions: SessionManager = Depends(get_sessions),
):
    """Получить историю сессии"""
    session = await sessions.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Сессия не найдена")
    return session
```

**SessionHistory** — Pydantic-модель для response_model (добавить в assistant/models.py):

```
class SessionMessage(BaseModel):
    role: str
    content: str
    timestamp: str

class SessionHistory(BaseModel):
    session_id: str
    user_id: str
    created_at: str
    messages: list[SessionMessage]
```

---

### 4. api/routes_users.py — пользователи

```
router = APIRouter(tags=["users"])

@router.get("/users")
async def list_users(
    mcp: MCPClient = Depends(get_mcp),
):
    """Список пользователей (для dropdown в UI)"""
    try:
        return await mcp.list_users()
    except Exception:
        logger.exception("Failed to fetch users")
        raise HTTPException(status_code=503, detail="CRM недоступна")
```

**Дополнение к MCPClient (этап 4)** — метод `list_users()`:
```
async def list_users(self, filter_status: str | None = None) -> list[dict]:
    text = await self.call_tool("list_users", {"filter_status": filter_status})
    return json.loads(text)
```
Нужно добавить в `mcp_client/client.py` при реализации.

---

### 5. requirements.txt

```
fastapi
uvicorn[standard]
chromadb
httpx
mcp[cli]
pydantic
```

`uvicorn[standard]` — включает uvloop и httptools.
**После финальной проверки**: выполнить `pip freeze > requirements.lock` для воспроизводимости (chromadb известен breaking changes между минорными версиями).

---

### 6. Порядок реализации

1. **requirements.txt** — зависимости
2. **assistant/models.py** — добавить SessionHistory, SessionMessage (к ChatRequest/ChatResponse из этапа 4)
3. **api/dependencies.py** — Depends-функции
4. **api/routes_chat.py** — роутер чата
5. **api/routes_users.py** — роутер пользователей
6. **main.py** — lifespan, CORS, exception handler, монтирование
7. **Тестирование** — curl/Swagger

### 7. Тестирование

```bash
# Запуск
pip install -r requirements.txt
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

**Проверки**:

```bash
# Health
curl http://localhost:8000/health
# → {"status": "ok"}

# Список пользователей
curl http://localhost:8000/api/users
# → [{"id": "usr_001", ...}, ...]

# Новая сессия
curl -X POST http://localhost:8000/api/chat \
  -H "Content-Type: application/json" \
  -d '{"user_id": "usr_001", "message": "Какие тарифы есть?"}'
# → {"session_id": "...", "reply": "...", "sources": [...]}

# Продолжение сессии
curl -X POST http://localhost:8000/api/chat \
  -H "Content-Type: application/json" \
  -d '{"user_id": "usr_001", "session_id": "...", "message": "Подробнее"}'

# История
curl http://localhost:8000/api/chat/history/{session_id}

# Пустое сообщение → 400
curl -X POST http://localhost:8000/api/chat \
  -H "Content-Type: application/json" \
  -d '{"user_id": "usr_001", "message": "  "}'

# Swagger UI
# http://localhost:8000/docs

# Веб-интерфейс
# http://localhost:8000/
```

**Что проверяем**:
- Lifespan стартует и проверяет Ollama
- AsyncExitStack — если MCP упадёт, RAG/LLM закроются
- POST /api/chat → ChatResponse (Pydantic)
- GET /api/users → список из MCP
- GET /api/chat/history/{id} → SessionHistory с response_model
- GET /health → {"status": "ok"}
- Пустое сообщение → 400, несуществующая сессия → 404
- Global exception handler → 500 с JSON
- Depends — типизированный доступ к сервисам
- Swagger на /docs показывает схемы всех моделей

---

## Учтённые замечания из ревью

1. ~~Lifespan не чистит при ошибке startup~~ → AsyncExitStack + push_async_callback
2. ~~list_users() пропущен в MCPClient~~ → добавить при реализации этапа 4
3. ~~Нет catch-all~~ → global exception handler, 500 с JSON
4. ~~orchestrator.sessions — инкапсуляция~~ → app.state.sessions отдельно
5. ~~app.state без типизации~~ → Depends-функции в api/dependencies.py
6. ~~Нет health endpoint~~ → GET /health
7. ~~routes_tickets.py не нужен~~ → убрать из дерева plan.md
8. ~~Нет response_model у history~~ → SessionHistory Pydantic-модель
9. ~~Global exception handler перехватывает HTTPException~~ → isinstance-проверка, re-raise HTTPException
10. ~~Проверка моделей через str(models)~~ → нормализация: split(":")[0] для сравнения без тега
11. ~~Версии не зафиксированы~~ → pip freeze > requirements.lock после финальной проверки

---

## Резюме

**Что получим**: работающий HTTP-сервер с REST API, корректным lifecycle, типизированным DI, Swagger UI и health check.

**Критерии успеха**:
- Lifespan через AsyncExitStack — cleanup при ошибках startup/shutdown
- Global exception handler — 500 с JSON для неожиданных ошибок, HTTPException пропускается
- POST /api/chat → ChatResponse, GET /api/users → list, GET /health → ok
- Depends-функции для типобезопасного доступа к сервисам
- SessionHistory response_model для Swagger
- Swagger на /docs с полными схемами
- GET / → web/index.html
