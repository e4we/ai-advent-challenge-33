# CloudPlan Support Assistant

AI-ассистент поддержки пользователей для вымышленного SaaS-сервиса CloudPlan (управление проектами). Использует RAG для ответов на основе базы знаний и MCP для доступа к данным CRM (пользователи, тикеты).

Учебный проект — День 33 AI Advent Challenge.

## Стек

- **Python + FastAPI** — бэкенд и REST API
- **ChromaDB** — векторное хранилище для RAG
- **Ollama** — локальные LLM (llama3.2) и эмбеддинги (nomic-embed-text)
- **MCP** — Model Context Protocol для доступа к CRM-данным
- **Vanilla HTML/CSS/JS** — веб-интерфейс чата

## Структура проекта

```
├── main.py                  # Точка входа FastAPI, lifespan
├── config.py                # Настройки (env vars)
├── requirements.txt
├── api/
│   ├── dependencies.py      # Depends-функции для DI
│   ├── routes_chat.py       # POST /api/chat, GET /api/chat/history/{session_id}
│   └── routes_users.py      # GET /api/users
├── assistant/
│   ├── models.py            # Pydantic-модели
│   ├── orchestrator.py      # RAG + MCP + LLM → ответ
│   ├── rag.py               # ChromaDB, эмбеддинги
│   ├── llm.py               # Обёртка Ollama (async, Semaphore)
│   ├── prompt.py            # Сборка промпта
│   └── session.py           # Хранение сессий (JSON)
├── mcp_server/
│   ├── server.py            # MCP-сервер (stdio)
│   ├── tools.py             # 10 MCP-tools (CRUD users + tickets)
│   ├── storage.py           # Чтение/запись JSON
│   └── data/                # users.json, tickets.json
├── mcp_client/
│   └── client.py            # MCP-клиент (subprocess)
├── knowledge/               # База знаний (6 Markdown-файлов)
└── web/
    └── index.html           # Веб-чат
```

## Требования

- Python 3.12+
- [Ollama](https://ollama.com/) с моделями:
  ```bash
  ollama pull llama3.2
  ollama pull nomic-embed-text
  ```

## Запуск

```bash
# Создать виртуальное окружение
python -m venv .venv
.venv/Scripts/activate   # Windows
# source .venv/bin/activate  # Linux/macOS

# Установить зависимости
pip install -r requirements.txt

# Убедиться что Ollama запущена
ollama serve

# Запустить сервер
uvicorn main:app --reload --port 8000
```

Открыть http://localhost:8000

## API

| Метод | Путь | Описание |
|-------|------|----------|
| `POST` | `/api/chat` | Отправить сообщение ассистенту |
| `GET` | `/api/chat/history/{session_id}` | История сессии |
| `GET` | `/api/users` | Список пользователей |
| `GET` | `/health` | Health check |
| `GET` | `/docs` | Swagger UI |

### Пример запроса

```bash
curl -X POST http://localhost:8000/api/chat \
  -H "Content-Type: application/json" \
  -d '{"user_id": "usr_001", "message": "Какие тарифы есть?"}'
```

## Конфигурация

Через переменные окружения (опционально):

| Переменная | По умолчанию | Описание |
|------------|-------------|----------|
| `OLLAMA_BASE_URL` | `http://localhost:11434` | URL Ollama |
| `LLM_MODEL` | `llama3.2` | Модель для генерации |
| `EMBED_MODEL` | `nomic-embed-text` | Модель для эмбеддингов |

## Архитектура

```
Браузер → FastAPI → Orchestrator
                       ├── RAGService → ChromaDB ← nomic-embed-text
                       ├── MCPClient  → MCP-сервер ← users.json / tickets.json
                       └── LLMService → Ollama llama3.2
```

Orchestrator собирает контекст параллельно (RAG + MCP) с graceful degradation, формирует промпт и отправляет в LLM.
