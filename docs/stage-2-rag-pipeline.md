# Этап 2: RAG-pipeline и база знаний

## Общее описание

Создание контента базы знаний на русском языке по вымышленному SaaS-продукту "CloudPlan" и реализация RAG-сервиса: парсинг Markdown-документов, генерация эмбеддингов через Ollama (nomic-embed-text), загрузка в ChromaDB (PersistentClient, cosine distance), семантический поиск.

## Что создаём

### Файлы
- `assistant/__init__.py` — пустой
- `assistant/rag.py` — класс RAGService (async, загрузка документов, поиск)
- `config.py` — конфигурация проекта (все настройки в одном месте)
- `knowledge/faq.md` — FAQ (~8 секций)
- `knowledge/getting-started.md` — Начало работы (~5 секций)
- `knowledge/billing.md` — Тарифы и оплата (~5 секций)
- `knowledge/api-docs.md` — API документация (~4 секции)
- `knowledge/integrations.md` — Интеграции (~4 секции)
- `knowledge/troubleshooting.md` — Устранение проблем (~5 секций)

### Зависимости
- `chromadb`
- `httpx`
- Ollama с моделью `nomic-embed-text`

---

## Подробный план реализации

### 1. config.py — конфигурация проекта

Единый файл настроек для всего проекта. Ключевые параметры можно переопределить через env vars.

```
import os
import sys
from pathlib import Path

# Пути
BASE_DIR = Path(__file__).parent
KNOWLEDGE_DIR = BASE_DIR / "knowledge"
CHROMA_PATH = BASE_DIR / "chroma_data"
SESSIONS_DIR = BASE_DIR / "sessions"

# Кодировка (Windows по умолчанию cp1252)
ENCODING = "utf-8"

# Ollama
OLLAMA_BASE_URL = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434")
LLM_MODEL = os.environ.get("LLM_MODEL", "llama3.2")       # NOTE: llama3.2 слабо работает с русским, рассмотреть gemma3:4b / qwen2.5:7b
EMBED_MODEL = os.environ.get("EMBED_MODEL", "nomic-embed-text")  # NOTE: для русского возможно лучше bge-m3

# ChromaDB
CHROMA_COLLECTION = "knowledge"

# RAG
RAG_TOP_K = 3
RAG_DISTANCE_THRESHOLD = 0.6   # cosine distance (0=идентично, 2=противоположно); калибровать на тестовых запросах

# LLM
LLM_TEMPERATURE = 0.3
LLM_NUM_CTX = 8192

# MCP
MCP_SERVER_CMD = [sys.executable, str(BASE_DIR / "mcp_server" / "server.py")]
```

Все пути через pathlib от BASE_DIR. OLLAMA_BASE_URL через env var для гибкости.

---

### 2. knowledge/ — контент базы знаний CloudPlan

Все файлы на русском языке. Каждый файл структурирован секциями `##`. Одна секция = один логический блок (вопрос-ответ, описание фичи, инструкция).

**Формат секции**:
```markdown
## Заголовок секции

Текст секции. 2-5 предложений с конкретной информацией.
Может содержать списки, но без вложенных заголовков ###.
Ключевые термины дублировать: "тарифы (планы)", "экспорт (export)".
```

**Требования к контенту**:
- Каждая секция самодостаточна (не опирается на предыдущие)
- Ключевые термины дублировать синонимами для улучшения retrieval
- Английские термины (API, Slack, PDF) сохранять — помогают nomic-embed-text
- Длина секции: 100-500 символов (оптимум для эмбеддинга)

#### faq.md (~8 секций)
- Что такое CloudPlan?
- Для кого предназначен CloudPlan?
- Сколько пользователей можно добавить в проект?
- Есть ли мобильное приложение?
- Как связаться с поддержкой?
- Какие браузеры поддерживаются?
- Можно ли использовать CloudPlan оффлайн?
- Какие языки интерфейса доступны?

#### getting-started.md (~5 секций)
- Регистрация аккаунта
- Создание первого проекта
- Приглашение участников команды
- Создание и назначение задач
- Настройка дашборда

#### billing.md (~5 секций)
- Обзор тарифов (Free / Pro / Enterprise)
- Что входит в бесплатный тариф
- Как перейти на Pro
- Оплата и способы платежа
- Возврат средств и отмена подписки

#### api-docs.md (~4 секции)
- Обзор REST API CloudPlan
- Аутентификация (API-ключи)
- Лимиты запросов по тарифам
- Вебхуки и уведомления

#### integrations.md (~4 секции)
- Интеграция со Slack
- Интеграция с Jira
- Интеграция с GitHub
- Подключение календарей (Google Calendar, Outlook)

#### troubleshooting.md (~5 секций)
- Не работает экспорт отчётов в PDF (export)
- Не приходят email-уведомления (notifications)
- Ошибка при добавлении участников
- Медленная загрузка дашборда
- Ошибка 500 при создании задачи

**Важно**: темы в troubleshooting.md намеренно совпадают с тикетами из тестовых данных MCP-сервера — это позволит ассистенту связать RAG-контекст с конкретными тикетами пользователей.

---

### 3. assistant/rag.py — RAGService (async)

```
class RAGService:
    __init__(self, ollama_base_url: str, embed_model: str, chroma_path: str, collection_name: str)
        - Создаёт httpx.AsyncClient с timeout=Timeout(60.0, connect=5.0)
        - Инициализирует ChromaDB PersistentClient(path=chroma_path)
        - Создаёт коллекцию с cosine distance:
            get_or_create_collection(name, metadata={"hnsw:space": "cosine"})
        - logging.getLogger(__name__)

    async load_documents(self, knowledge_dir: str | Path) -> int
        - Вычисляет хеш контента всех .md файлов (_compute_content_hash)
        - Сравнивает с сохранённым хешем (chroma_path/.content_hash)
        - Если хеш совпадает и коллекция не пуста — skip (лог: "Контент не изменился")
        - Если хеш отличается или коллекция пуста — полная загрузка:
            - Удалить существующую коллекцию, создать заново
            - glob("*.md") по knowledge_dir
            - Для каждого файла: _parse_markdown() → список чанков
            - Логировать предупреждение для чанков < 50 или > 1500 символов
            - Для каждого чанка: await _get_embedding() → вектор
            - collection.add(ids, documents, embeddings, metadatas)  # через asyncio.to_thread
            - Сохранить новый хеш в .content_hash
        - Возвращает количество чанков в коллекции
        - Логирует: "Загружено N чанков из M файлов"

    async search(self, query: str, n_results: int = 3) -> list[RAGResult]
        - await _get_embedding(query) → вектор запроса
        - asyncio.to_thread(collection.query, ...) — не блокирует event loop
        - Фильтрует результаты по distance < RAG_DISTANCE_THRESHOLD
        - Возвращает список RAGResult

    async force_reload(self, knowledge_dir: str | Path) -> int
        - Удаляет коллекцию и .content_hash
        - Вызывает load_documents()

    async close(self)
        - await self._http_client.aclose()
        - Вызывается из lifespan FastAPI

    _parse_markdown(self, file_path: Path) -> list[dict]
        - Читает файл (encoding=config.ENCODING)
        - Разбивает по re.split(r'^## ', text, flags=re.MULTILINE)
        - Для каждой секции: {text: str, source: str, heading: str}
        - source = имя файла (faq.md, billing.md)
        - heading = первая строка секции (текст заголовка)
        - Пропускает пустые секции и текст до первого ##
        - Логирует предупреждение для аномальных размеров

    async _get_embedding(self, text: str) -> list[float]
        - POST запрос к Ollama: {model: embed_model, input: text}
        - URL: {ollama_base_url}/api/embed
        - Обработка ошибок:
            - httpx.ConnectError → сообщение "Ollama не доступна по {url}"
            - httpx.TimeoutException → "Таймаут при генерации эмбеддинга (модель загружается?)"
            - HTTP 404 → "Модель {embed_model} не найдена. Выполните: ollama pull {embed_model}"
            - HTTP 500 → "Ошибка Ollama при генерации эмбеддинга"
            - Отсутствие ключа embeddings в ответе → "Неожиданный формат ответа Ollama"
        - Возвращает вектор

    _generate_chunk_id(self, source: str, heading: str) -> str
        - Формат: "{source}::{heading}"
        - Детерминированный — при повторной загрузке ID совпадают

    _compute_content_hash(self, knowledge_dir: Path) -> str
        - Читает все .md файлы, сортирует по имени
        - hashlib.sha256 от конкатенации содержимого
        - Возвращает hex-строку
```

**RAGResult** (dataclass):
```
@dataclass
class RAGResult:
    text: str         # текст чанка
    source: str       # имя файла (billing.md)
    heading: str      # заголовок секции
    distance: float   # cosine distance (меньше = релевантнее)
```

**Ключевые решения**:
- **Async-first**: httpx.AsyncClient, async методы — не блокирует event loop FastAPI
- **ChromaDB cosine distance**: явно `metadata={"hnsw:space": "cosine"}` при создании коллекции
- **PersistentClient** — данные на диске, быстрый рестарт
- **Автоинвалидация кеша**: хеш контента .md файлов, auto-reload при изменении
- **ChromaDB через asyncio.to_thread()**: синхронные вызовы ChromaDB не блокируют event loop
- **close()** — корректное закрытие httpx клиента
- **Timeout 60s** — первый вызов nomic-embed-text может загружать модель в память
- **Порог distance 0.6** — для cosine, калибруется на тестовых запросах; 1.0 слишком мягкий (ортогональные векторы = шум)

---

### 4. Порядок реализации

1. **config.py** — конфигурация (используется дальше)
2. **knowledge/*.md** — 6 файлов контента CloudPlan
3. **assistant/rag.py** — RAGService (async)
4. **Тестирование** — загрузка + поисковые запросы

### 5. Тестирование

```python
# Тестовый скрипт (запускать из корня проекта)
import asyncio
from assistant.rag import RAGService
from config import *

async def main():
    rag = RAGService(OLLAMA_BASE_URL, EMBED_MODEL, str(CHROMA_PATH), CHROMA_COLLECTION)
    try:
        count = await rag.load_documents(KNOWLEDGE_DIR)
        print(f"Чанков в коллекции: {count}")

        # Повторный вызов — skip (контент не изменился)
        count2 = await rag.load_documents(KNOWLEDGE_DIR)
        print(f"Повторный вызов: {count2} (должен быть skip)")

        # Тестовые запросы
        queries = [
            "Какие тарифы есть?",
            "Как экспортировать отчёт в PDF?",
            "Интеграция со Slack",
            "Не приходят уведомления на почту",
            "Как получить API-ключ?",
        ]
        for q in queries:
            results = await rag.search(q)
            print(f"\n--- {q} ---")
            for r in results:
                print(f"  [{r.source} > {r.heading}] distance={r.distance:.3f}")
    finally:
        await rag.close()

asyncio.run(main())
```

**Что проверяем**:
- load_documents() загружает ~25-30 чанков без ошибок
- Повторный вызов — skip (хеш совпадает)
- "Какие тарифы" → billing.md (distance < 0.6)
- "Экспорт PDF" → troubleshooting.md
- "Slack" → integrations.md
- "Уведомления" → troubleshooting.md
- Если distance для очевидных совпадений > 0.6 — модель плохо работает с русским, переключиться на bge-m3 через env var `EMBED_MODEL=bge-m3`
- force_reload() — пересоздаёт коллекцию и загружает заново
- close() — без предупреждений о незакрытых соединениях

---

## Учтённые замечания из ревью

1. ~~ChromaDB L2 по умолчанию~~ → явно `metadata={"hnsw:space": "cosine"}`
2. ~~Sync httpx блокирует event loop~~ → async httpx.AsyncClient, async-методы
3. ~~Обработка ошибок Ollama~~ → ConnectError, Timeout, 404, 500, невалидный ответ, timeout 60s
4. ~~Порог 1.5 слишком мягкий~~ → снижен до 0.6, калибровка на тестах (1.0 = ортогональные векторы = шум)
5. ~~httpx без close()~~ → метод close(), вызов в lifespan
6. ~~Нет автоинвалидации кеша~~ → хеш контента .md, auto-reload при изменении
7. ~~split("## ") ненадёжен~~ → re.split(r'^## ', flags=MULTILINE)
8. ~~nomic-embed-text хуже на русском~~ → дублирование терминов в контенте, тесты distance, fallback bge-m3 через env var EMBED_MODEL
9. ~~ChromaDB sync в async~~ → asyncio.to_thread() для query/add
10. ~~Config без env vars~~ → os.environ.get для OLLAMA_BASE_URL, LLM_MODEL, EMBED_MODEL
11. ~~num_ctx=4096~~ → исправлено на 8192 (согласовано с stage-3)
12. ~~RAG без стратегии "не знаю"~~ → пустой RAG-контекст заменяется на явное сообщение "не найдено" (в stage-3 prompt.py)
11. ~~Аномальные чанки~~ → предупреждение для < 50 или > 1500 символов

---

## Резюме

**Что получим**: async RAG-pipeline с русскоязычной документацией CloudPlan, загрузка в ChromaDB (cosine distance, PersistentClient), семантический поиск через Ollama-эмбеддинги, автоинвалидация кеша.

**Критерии успеха**:
- 6 Markdown-файлов, ~25-30 секций, русский язык с дублированием ключевых терминов
- Парсинг через regex, чанкинг по `##` заголовкам
- Эмбеддинги через Ollama nomic-embed-text (`/api/embed`), async
- ChromaDB PersistentClient с cosine distance
- Автоинвалидация по хешу контента + force_reload()
- Корректная обработка ошибок Ollama (таймауты, отсутствие модели)
- Тестовые запросы находят правильные секции (distance < 0.6)
- close() корректно освобождает ресурсы
