# Этап 3: LLM и промпты

## Общее описание

Async-обёртка над Ollama API для генерации ответов (llama3.2) и модуль сборки промптов, который компонует системную инструкцию, RAG-контекст, CRM-данные пользователя, историю диалога и текущий вопрос в массив messages.

## Что создаём

### Файлы
- `assistant/llm.py` — класс LLMService (async, обёртка над Ollama /api/chat)
- `assistant/prompt.py` — build_prompt, SYSTEM_PROMPT, ChatMessage TypedDict

### Зависимости
- `httpx` (уже установлен для этапа 2)
- Ollama с моделью `llama3.2`

---

## Подробный план реализации

### 1. assistant/llm.py — LLMService

Async-обёртка над Ollama Chat API с ограничением параллельных генераций.

```
class LLMService:
    __init__(self, ollama_base_url: str, model: str, temperature: float, num_ctx: int, max_concurrent: int = 1)
        - Создаёт httpx.AsyncClient с timeout=Timeout(connect=5.0, read=120.0, write=10.0, pool=5.0)
        - self._semaphore = asyncio.Semaphore(max_concurrent)
          (защита от параллельных генераций, Ollama на CPU не тянет)
        - Сохраняет параметры модели
        - logging.getLogger(__name__)

    async generate(self, messages: list[ChatMessage]) -> str
        - async with self._semaphore:  # ограничение параллелизма
            - POST {ollama_base_url}/api/chat
            - Body:
                {
                    "model": self.model,
                    "messages": messages,
                    "stream": false,
                    "options": {
                        "temperature": self.temperature,
                        "num_ctx": self.num_ctx
                    }
                }
            - Извлекает response["message"]["content"]
            - Логирует: время генерации, длину ответа
            - Возвращает текст (str)
        - Обработка ошибок — raise кастомных исключений:
            - httpx.ConnectError → raise OllamaConnectionError("Ollama не доступна")
            - httpx.TimeoutException → raise OllamaTimeoutError("Таймаут генерации")
            - HTTP 404 → raise ModelNotFoundError("Модель не найдена, выполните: ollama pull {model}")
            - HTTP 500 → raise OllamaError("Ошибка Ollama при генерации")
            - Отсутствие ключей → raise OllamaError("Неожиданный формат ответа")

    async close(self)
        - await self._http_client.aclose()

    async __aenter__(self) -> Self
        - return self

    async __aexit__(self, *args)
        - await self.close()
```

**Кастомные исключения** (в том же файле или отдельный assistant/exceptions.py):
```
class OllamaError(Exception): ...
class OllamaConnectionError(OllamaError): ...
class OllamaTimeoutError(OllamaError): ...
class ModelNotFoundError(OllamaError): ...
```

**Ключевые решения**:
- **asyncio.Semaphore(1)** — только одна генерация одновременно (CPU Ollama)
- **Кастомные исключения** — вызывающий код чётко отличает ошибки от ответов
- **Async context manager** — корректный lifecycle: `async with LLMService(...) as llm:`
- **Timeout 120s read** — llama3.2 на CPU генерирует 30-60с
- **stream: false** — для MVP; структура позволяет добавить streaming позже

---

### 2. assistant/prompt.py — сборка промптов

#### Типы

```
from typing import Literal, TypedDict

class ChatMessage(TypedDict):
    role: Literal["system", "user", "assistant"]
    content: str
```

ChatMessage используется в build_prompt, LLMService.generate и orchestrator.

#### Константы

```
SYSTEM_PROMPT: Final[str] = """..."""

MAX_HISTORY_PAIRS: Final[int] = 4
```

#### SYSTEM_PROMPT

```
Ты — ассистент поддержки сервиса CloudPlan (система управления проектами и задачами).

Правила:
- Отвечай на русском языке. Всегда отвечай на русском, даже если база знаний содержит английские термины
- Отвечай ТОЛЬКО на основе предоставленной базы знаний. Если информации нет — честно скажи, что не знаешь, и предложи обратиться в поддержку
- НЕ ПРИДУМЫВАЙ информацию, которой нет в базе знаний
- Учитывай тариф пользователя при ответе о доступных функциях
- Если у пользователя есть открытые тикеты по теме вопроса — упомяни их
- Будь вежлив и конкретен
- Давай короткие, по существу ответы (2-4 предложения для простых вопросов)
```

#### build_prompt

```
build_prompt(
    rag_results: list[RAGResult],
    user_profile: dict | None,
    user_tickets: list[dict] | None,
    conversation_history: list[ChatMessage],
    user_message: str
) -> list[ChatMessage]
```

**Порядок контекстов в system message** (оптимизирован для lost-in-the-middle):

```
{SYSTEM_PROMPT}

{Профиль пользователя}     ← короткий, важный, в начале
{RAG-контекст}              ← самый большой блок, в середине
{Открытые тикеты}           ← рядом с вопросом, модель лучше свяжет
```

Формирование итогового массива messages:
1. System message (промпт + контексты)
2. История (последние MAX_HISTORY_PAIRS пар, обрезанная и валидированная)
3. Текущий вопрос пользователя

**Грубая проверка бюджета токенов**:
- После сборки system message: `estimated_tokens = len(system_content) // 2`  (кириллица ≈ 1-2 токена/символ, не 0.25)
- Если estimated_tokens > num_ctx * 0.6 — обрезать RAG-контекст (убрать наименее релевантный чанк)
- Логировать warning если бюджет > 70%

#### Вспомогательные функции

```
_format_user_context(user_profile: dict) -> str
    - Формирует блок "=== ПРОФИЛЬ ПОЛЬЗОВАТЕЛЯ ==="
    - Извлекает: name, email, plan, status, registered_at
    - Если user_profile is None — пустая строка

_format_rag_context(rag_results: list[RAGResult]) -> str
    - Формирует блок "=== БАЗА ЗНАНИЙ ==="
    - Каждый чанк: [Источник: source > heading]\n<текст>
    - Если пуст — "В базе знаний не найдено релевантной информации по данному вопросу."

_format_tickets_context(tickets: list[dict]) -> str
    - Формирует блок "=== ОТКРЫТЫЕ ТИКЕТЫ ПОЛЬЗОВАТЕЛЯ ==="
    - Принимает УЖЕ отфильтрованный список (фильтрация open/in_progress — в orchestrator, этап 4)
    - Формат: #id | subject | Статус: status | Приоритет: priority
    - Если пуст — пустая строка

_trim_history(conversation_history: list[ChatMessage], max_pairs: int) -> list[ChatMessage]
    - Валидирует чередование ролей:
        - Проходит по списку, оставляет только корректные пары (user → assistant)
        - Если две подряд одинаковые роли — берёт последнюю, логирует warning
    - Обрезает до последних max_pairs пар
    - Возвращает нормализованный список
```

Все _format_* — чистые функции, возвращают `-> str`, нет side effects.

---

### 3. Обновлённый бюджет контекста (8192 токенов)

По рекомендации ревью: `num_ctx=8192` (llama3.2 поддерживает до 128K, Ollama аллоцирует по факту).

Примерная раскладка (русский, ~2 символа/токен для кириллицы):
- System prompt: ~400 токенов
- Профиль: ~200 токенов
- RAG-контекст (3 чанка): ~800-1500 токенов
- Тикеты (2-3 открытых): ~400 токенов
- История (4 пары): ~1600-3200 токенов
- Текущий вопрос: ~100-200 токенов
- **Итого вход**: ~3500-5500 токенов
- **Остаток на ответ**: ~2700-4700 токенов — достаточно, но без большого запаса

---

### 4. Порядок реализации

1. **assistant/prompt.py** — ChatMessage, SYSTEM_PROMPT, build_prompt, вспомогательные функции
2. **assistant/llm.py** — LLMService, кастомные исключения
3. **Тестирование** — ручная сборка промпта + отправка в Ollama

### 5. Тестирование

```python
import asyncio
from assistant.llm import LLMService
from assistant.prompt import build_prompt, ChatMessage
from assistant.rag import RAGResult
from config import *

async def main():
    async with LLMService(OLLAMA_BASE_URL, LLM_MODEL, LLM_TEMPERATURE, LLM_NUM_CTX) as llm:
        # Тестовые данные (имитация RAG + MCP)
        rag_results = [
            RAGResult(
                text="CloudPlan предлагает три тарифа: Free, Pro, Enterprise...",
                source="billing.md", heading="Обзор тарифов", distance=0.45
            )
        ]
        user_profile = {
            "name": "Алексей Петров", "email": "alex.petrov@example.com",
            "plan": "pro", "status": "active", "registered_at": "2025-08-15"
        }
        user_tickets = [
            {"id": "tkt_001", "subject": "Не работает экспорт", "status": "open", "priority": "high"}
        ]

        # Тест 1: полный промпт
        messages = build_prompt(rag_results, user_profile, user_tickets, [], "Какие тарифы есть?")
        reply = await llm.generate(messages)
        print(f"Ответ: {reply}")

        # Тест 2: без RAG (ассистент должен сказать что не знает)
        messages2 = build_prompt([], user_profile, user_tickets, [], "Как настроить LDAP?")
        reply2 = await llm.generate(messages2)
        print(f"Без RAG: {reply2}")

        # Тест 3: с историей
        history: list[ChatMessage] = [
            {"role": "user", "content": "Привет"},
            {"role": "assistant", "content": "Здравствуйте! Чем могу помочь?"}
        ]
        messages3 = build_prompt(rag_results, user_profile, user_tickets, history, "Расскажи подробнее")
        reply3 = await llm.generate(messages3)
        print(f"С историей: {reply3}")

asyncio.run(main())
```

**Что проверяем**:
- build_prompt формирует корректный массив ChatMessage
- Порядок контекстов: Профиль → RAG → Тикеты
- История нормализуется и обрезается
- LLMService генерирует ответ на русском
- Ответ учитывает RAG-контекст и профиль
- Без RAG — ассистент говорит "не знаю"
- Semaphore работает (вторая генерация ждёт первую)
- async with — корректное закрытие

---

## Учтённые замечания из ревью

1. ~~num_ctx=4096 мало для русского~~ → увеличен до 8192
2. ~~Нет Semaphore~~ → asyncio.Semaphore(1) в LLMService
3. ~~Ошибки — строки vs исключения~~ → raise кастомных исключений (OllamaError hierarchy)
4. ~~_trim_history не валидирует~~ → валидация чередования ролей, нормализация
5. ~~Порядок контекстов~~ → Профиль → RAG → Тикеты (оптимизация lost-in-the-middle)
6. ~~list[dict] слабая типизация~~ → ChatMessage TypedDict
7. ~~Нет async context manager~~ → __aenter__/__aexit__
8. ~~Нет проверки бюджета~~ → грубая оценка len//2 (кириллица!), обрезка RAG если > 60% num_ctx
9. ~~Оценка токенов len//4~~ → len//2 для кириллицы (1-2 токена/символ, не 0.25)
10. ~~Нет стратегии "не знаю"~~ → пустой RAG → явное сообщение "не найдено релевантной информации"

---

## Резюме

**Что получим**: async LLM-обёртка с Semaphore и кастомными исключениями + структурированная сборка промптов с оптимизированным порядком контекстов и проверкой бюджета токенов.

**Критерии успеха**:
- LLMService (async, context manager) корректно вызывает Ollama /api/chat
- Semaphore(1) — только одна генерация одновременно
- Кастомные исключения для всех типов ошибок Ollama
- ChatMessage TypedDict для типобезопасности
- build_prompt: порядок Профиль → RAG → Тикеты, лимит 4 пары истории
- Валидация и нормализация истории (чередование ролей)
- Грубая проверка бюджета токенов (len//2 для кириллицы), обрезка RAG при переполнении
- num_ctx=8192 — необходимо для русского текста (кириллица ≈ 2x токенов vs латиница)
- Ответы на русском, по делу, без галлюцинаций
