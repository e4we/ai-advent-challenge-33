# Ассистент поддержки пользователей — Общий план

## Контекст

Учебный мини-сервис (День 33 AI Advent Challenge): AI-ассистент для поддержки пользователей, который отвечает на вопросы о продукте с использованием RAG и учитывает контекст пользователя/тикетов через MCP.

## Стек

- **Python + FastAPI** — бэкенд и REST API
- **ChromaDB** — векторное хранилище для RAG
- **Ollama llama3.2** — локальная LLM для генерации ответов
- **Ollama nomic-embed-text** — локальная модель для эмбеддингов
- **MCP-сервер (Python, JSON-файлы)** — CRM: пользователи + тикеты (полный CRUD)
- **REST API + веб-чат (HTML/JS)** — интерфейс

## Структура проекта

```
support-assistant/
├── main.py                      # Точка входа FastAPI
├── config.py                    # Настройки
├── requirements.txt
├── api/
│   ├── routes_chat.py           # POST /api/chat, GET /api/chat/history/{session_id}
│   ├── routes_users.py          # GET /api/users (для UI)
│   └── dependencies.py          # Depends-функции для типизированного доступа к сервисам
├── assistant/
│   ├── models.py                # Pydantic-модели: ChatRequest, ChatResponse, SessionHistory
│   ├── orchestrator.py          # Главная логика: вопрос → RAG + MCP → LLM → ответ
│   ├── rag.py                   # ChromaDB: загрузка документов, поиск (async)
│   ├── llm.py                   # Обёртка над Ollama (async, Semaphore)
│   ├── prompt.py                # Сборка промпта, ChatMessage TypedDict
│   └── session.py               # Персистентное хранение сессий (asyncio.to_thread)
├── mcp_server/
│   ├── server.py                # MCP-сервер (stdio transport)
│   ├── tools.py                 # 10 MCP-tools (CRUD users + tickets)
│   ├── storage.py               # Чтение/запись JSON-файлов
│   └── data/
│       ├── users.json           # 5-7 пользователей
│       └── tickets.json         # 8-12 тикетов
├── mcp_client/
│   └── client.py                # MCP-клиент (stdio, subprocess)
├── sessions/                    # Персистентное хранение сессий (JSON-файлы)
├── knowledge/
│   ├── faq.md                   # FAQ (~8 секций)
│   ├── getting-started.md       # Начало работы (~5)
│   ├── billing.md               # Тарифы и оплата (~5)
│   ├── api-docs.md              # API документация (~4)
│   ├── integrations.md          # Интеграции (~4)
│   └── troubleshooting.md       # Устранение проблем (~5)
└── web/
    └── index.html               # Веб-чат (HTML + CSS + JS)
```

## Схема взаимодействия

```
Браузер (index.html)
    │ POST /api/chat {user_id, session_id, message}
    ▼
FastAPI (main.py → routes_chat.py)
    │
    ▼
Orchestrator
    ├──► RAGService.search(message) ──► ChromaDB ◄── nomic-embed-text (Ollama)
    ├──► MCPClient.get_user(user_id) ──► MCP-сервер ◄── users.json
    ├──► MCPClient.list_tickets(user_id) ──► MCP-сервер ◄── tickets.json
    │
    ▼
PromptBuilder.build_prompt(system + RAG + CRM + history + message)
    │
    ▼
LLMService.generate(messages) ──► Ollama llama3.2
    │
    ▼
ChatResponse {session_id, reply, sources}
```

## API Endpoints

| Метод | Путь | Описание |
|-------|------|----------|
| `POST` | `/api/chat` | Отправить сообщение ассистенту |
| `GET` | `/api/chat/history/{session_id}` | История сессии |
| `GET` | `/api/users` | Список пользователей (для dropdown) |
| `GET` | `/` | Веб-интерфейс |

### Модели запросов/ответов

**ChatRequest**: `user_id: str`, `session_id: str | None`, `message: str`
**ChatResponse**: `session_id: str`, `reply: str`, `sources: list[str]`

## MCP Tools (10 штук)

### Users (5)
| Tool | Параметры | Описание |
|------|-----------|----------|
| `get_user` | `user_id` | Профиль пользователя |
| `list_users` | `filter_status?` | Список пользователей |
| `create_user` | `name, email, plan` | Создать пользователя |
| `update_user` | `user_id, fields` | Обновить поля |
| `delete_user` | `user_id` | Удалить пользователя |

### Tickets (5)
| Tool | Параметры | Описание |
|------|-----------|----------|
| `get_ticket` | `ticket_id` | Получить тикет |
| `list_tickets` | `user_id?, status?` | Список тикетов |
| `create_ticket` | `user_id, subject, description, priority?` | Создать тикет |
| `update_ticket` | `ticket_id, fields` | Обновить тикет |
| `add_ticket_message` | `ticket_id, sender, text` | Добавить сообщение |

## Схемы данных

### User
```
id: str (usr_001)
name: str
email: str
plan: "free" | "pro" | "enterprise"
status: "active" | "suspended" | "churned"
registered_at: datetime ISO
```

### Ticket
```
id: str (tkt_001)
user_id: str
subject: str
description: str
status: "open" | "in_progress" | "resolved" | "closed"
priority: "low" | "medium" | "high" | "critical"
messages: [{sender: "user"|"assistant"|"agent", text: str, timestamp: datetime}]
created_at: datetime ISO
updated_at: datetime ISO
```

## Хранение сессий

Персистентное хранение в JSON-файлах: `sessions/{session_id}.json`

```
Session {
    session_id: str (uuid)
    user_id: str
    created_at: datetime ISO
    messages: [{role: "user"|"assistant", content: str, timestamp: datetime}]
}
```

При каждом сообщении файл сессии перезаписывается. При старте сервера существующие сессии доступны через `GET /api/chat/history/{session_id}`.

## RAG Pipeline

- **Продукт**: вымышленный SaaS "CloudPlan" (управление проектами)
- **Контент**: 6 Markdown-файлов, ~25-30 секций
- **Чанкинг**: по заголовкам `##` (одна секция = один chunk)
- **Эмбеддинги**: Ollama nomic-embed-text
- **Хранилище**: ChromaDB PersistentClient, коллекция "knowledge"
- **Поиск**: top-3, cosine distance, порог < 1.0
- **Метаданные**: source (имя файла), heading (заголовок секции)

## Prompt Engineering

**Системный промпт**: роль ассистента CloudPlan, правила (русский язык, использовать базу знаний, учитывать тариф, не выдумывать)

**Порядок контекстов (в system message)** — оптимизирован для lost-in-the-middle:
1. `=== ПРОФИЛЬ ПОЛЬЗОВАТЕЛЯ ===` — короткий, важный, в начале
2. `=== БАЗА ЗНАНИЙ ===` — top-3 RAG-чанка с указанием источника
3. `=== ОТКРЫТЫЕ ТИКЕТЫ ===` — ближе к вопросу, модель лучше связывает

**Параметры LLM**: temperature=0.3, num_ctx=8192

## Инициализация (lifespan)

1. Проверка Ollama (наличие llama3.2, nomic-embed-text)
2. Инициализация ChromaDB
3. Загрузка базы знаний (если коллекция пуста)
4. Запуск MCP-сервера (subprocess, stdio)
5. Проверка/создание JSON-данных
6. Создание экземпляров сервисов в app.state

## Зависимости (requirements.txt)

```
fastapi
uvicorn
chromadb
httpx
mcp
```

## Конфигурация (config.py)

```
OLLAMA_BASE_URL = "http://localhost:11434"
LLM_MODEL = "llama3.2"
EMBED_MODEL = "nomic-embed-text"
CHROMA_PATH = "./chroma_data"
CHROMA_COLLECTION = "knowledge"
KNOWLEDGE_DIR = "./knowledge"
MCP_SERVER_CMD = [sys.executable, "mcp_server/server.py"]  # sys.executable для корректного venv
RAG_TOP_K = 3
RAG_DISTANCE_THRESHOLD = 1.0   # cosine distance
LLM_TEMPERATURE = 0.3
LLM_NUM_CTX = 8192
```

---

## Этапы реализации (6 этапов)

### Этап 1: MCP-сервер
MCP-сервер на FastMCP с полным CRUD для пользователей и тикетов. JSON-хранилище (utf-8, атомарная запись), stdio transport. Синхронные tools с Literal-типами и docstrings. Тестовые данные на русском. Логирование в stderr.

### Этап 2: RAG-pipeline и база знаний
Контент по CloudPlan на русском (6 Markdown-файлов, дублирование терминов). Async RAGService: парсинг regex, эмбеддинги через Ollama (httpx.AsyncClient, timeout 60s), ChromaDB PersistentClient с cosine distance. Автоинвалидация кеша по хешу контента. config.py с env vars.

### Этап 3: LLM и промпты
Async LLMService с Semaphore(1), кастомными исключениями, async context manager. Сборка промптов: порядок Профиль → RAG → Тикеты, ChatMessage TypedDict, валидация истории, проверка бюджета токенов. num_ctx=8192.

### Этап 4: Оркестратор и MCP-клиент
MCPClient (AsyncExitStack, result.isError, фильтрация None-args). Orchestrator: gather+return_exceptions для graceful degradation. SessionManager через asyncio.to_thread(). Pydantic-модели в assistant/models.py.

### Этап 5: FastAPI и REST API
Lifespan через AsyncExitStack (cleanup при ошибках). Depends-функции для типизации. Global exception handler. GET /health. SessionHistory response_model. Swagger на /docs.

### Этап 6: Веб-интерфейс
Один HTML-файл (ванильный CSS+JS). Чат с пузырьками, источниками, таймером загрузки. XSS-защита (escapeHtml), AbortController, умный auto-scroll, aria-live. Мобильная адаптация (dvh, медиа-запросы).

## Верификация (end-to-end)

1. Запустить Ollama с моделями llama3.2 и nomic-embed-text
2. `pip install -r requirements.txt`
3. `uvicorn main:app --reload`
4. Открыть `http://localhost:8000`
5. Выбрать пользователя из dropdown
6. Задать вопрос "Какие тарифы есть?" — должен ответить из RAG
7. Задать вопрос "Почему не работает экспорт?" — должен учесть контекст тикета пользователя
8. Проверить что sources отображаются под ответом
