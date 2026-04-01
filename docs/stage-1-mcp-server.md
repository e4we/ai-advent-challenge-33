# Этап 1: MCP-сервер (CRM)

## Общее описание

Изолированный MCP-сервер на базе FastMCP, предоставляющий полный CRUD для пользователей и тикетов через stdio transport. Хранилище — JSON-файлы. Включает предзаполненные тестовые данные на русском языке.

## Что создаём

### Файлы
- `mcp_server/__init__.py` — пустой, делает пакет импортируемым
- `mcp_server/server.py` — точка входа: импорт mcp из tools.py, запуск mcp.run()
- `mcp_server/tools.py` — экземпляр FastMCP + определения 10 MCP-tools + инициализация storage
- `mcp_server/storage.py` — класс JSONStorage для работы с JSON-файлами
- `mcp_server/data/users.json` — 6 предзаполненных пользователей
- `mcp_server/data/tickets.json` — 10 предзаполненных тикетов

### Зависимости
- `mcp[cli]` (Python SDK, включает FastMCP)

---

## Подробный план реализации

### 1. storage.py — JSONStorage

Класс для чтения/записи JSON-файлов. Без блокировок — stdio transport обрабатывает запросы последовательно (один за раз), конкурентности нет.

```
class JSONStorage:
    __init__(self, file_path: Path, id_prefix: str)
        - file_path: Path к JSON-файлу (через pathlib)
        - id_prefix: префикс для автогенерации ID ("usr", "tkt")
        - При инициализации проверяет что файл существует и валидный JSON

    read_all(self) -> list[dict]
        - Читает весь JSON-файл, возвращает список записей
        - encoding="utf-8" явно

    get_by_id(self, record_id: str) -> dict | None
        - Ищет запись по полю "id"
        - Возвращает None если не найдена

    filter_by(self, **kwargs) -> list[dict]
        - Фильтрует записи по произвольным полям
        - Пример: filter_by(user_id="usr_001", status="open")
        - Пропускает поля со значением None (не фильтрует по ним)

    create(self, record: dict) -> dict
        - Добавляет запись в файл
        - Генерирует id если не указан (формат: {prefix}_NNN)
        - Возвращает созданную запись

    update(self, record_id: str, fields: dict) -> dict | None
        - Обновляет указанные поля записи
        - Возвращает обновлённую запись или None если не найдена

    delete(self, record_id: str) -> bool
        - Удаляет запись по id
        - Возвращает True если удалена, False если не найдена

    _read_file(self) -> list[dict]
        - Внутренний метод: чтение файла (encoding="utf-8")

    _write_file(self, data: list[dict]) -> None
        - Внутренний метод: атомарная запись (temp file + os.replace())
        - encoding="utf-8", ensure_ascii=False
```

**Генерация ID**: при create() если id не указан:
- Читает все записи, парсит числовую часть ID (с обработкой ValueError)
- Берёт max + 1, форматирует как `{prefix}_{NNN:03d}`
- Префикс задаётся при создании JSONStorage

**Атомарная запись**: _write_file() пишет во временный файл в той же директории, затем `os.replace()` — защита от повреждения при сбое.

**Кодировка**: все файловые операции явно указывают `encoding="utf-8"` (Windows по умолчанию использует cp1252).

**Обработка ошибок**:
- Файл не найден / невалидный JSON → исключение при инициализации (инфраструктурная ошибка)
- Бизнес-ошибки (не найден ID) → возвращают None/False, обрабатываются на уровне tools

---

### 2. tools.py — FastMCP + 10 MCP Tools

Файл создаёт экземпляр `mcp = FastMCP("CRM Support Server")`, инициализирует storage, определяет все tools через `@mcp.tool()`.

**Важные принципы**:
- Все tools — **синхронные** функции (FastMCP сам обернёт в async)
- Enum-параметры используют **`Literal`** типы для генерации корректной JSON Schema
- Каждый tool имеет **docstring** на русском (используется как описание в MCP)
- Бизнес-ошибки → текстовая строка, инфра-ошибки → исключение (MCP вернёт `isError: true`)
- Формат возврата: JSON.dumps(ensure_ascii=False, indent=2)

**Инициализация storage** (на уровне модуля):

```
DATA_DIR = Path(__file__).parent / "data"
users_storage = JSONStorage(DATA_DIR / "users.json", id_prefix="usr")
tickets_storage = JSONStorage(DATA_DIR / "tickets.json", id_prefix="tkt")
```

**Логирование**: `logging.getLogger(__name__)` с выводом в stderr (stdout занят stdio transport).

#### Users (5 tools)

**get_user(user_id: str) -> str**
```
docstring: "Получить профиль пользователя по ID"
```
- Вызывает `users_storage.get_by_id(user_id)`
- Если не найден: возвращает текст "Пользователь {user_id} не найден"

**list_users(status: Literal["active", "suspended", "churned"] | None = None) -> str**
```
docstring: "Получить список пользователей. Опционально фильтр по статусу"
```
- Если status указан: `users_storage.filter_by(status=status)`
- Иначе: `users_storage.read_all()`

**create_user(name: str, email: str, plan: Literal["free", "pro", "enterprise"] = "free") -> str**
```
docstring: "Создать нового пользователя"
```
- Создаёт запись: id (авто), name, email, plan, status="active", registered_at=now()

**update_user(user_id: str, name: str | None = None, email: str | None = None, plan: Literal["free", "pro", "enterprise"] | None = None, status: Literal["active", "suspended", "churned"] | None = None) -> str**
```
docstring: "Обновить данные пользователя. Указывайте только изменяемые поля"
```
- Собирает dict из не-None параметров
- Если не найден: текст ошибки

**delete_user(user_id: str) -> str**
```
docstring: "Удалить пользователя по ID"
```
- Возвращает подтверждение или текст ошибки

#### Tickets (5 tools)

**get_ticket(ticket_id: str) -> str**
```
docstring: "Получить тикет по ID, включая историю сообщений"
```

**list_tickets(user_id: str | None = None, status: Literal["open", "in_progress", "resolved", "closed"] | None = None) -> str**
```
docstring: "Получить список тикетов. Опционально фильтр по user_id и/или статусу"
```

**create_ticket(user_id: str, subject: str, description: str, priority: Literal["low", "medium", "high", "critical"] = "medium") -> str**
```
docstring: "Создать новый тикет для пользователя"
```
- Проверяет что user_id существует в users_storage
- Создаёт: id (авто), user_id, subject, description, status="open", priority, messages=[], created_at=now(), updated_at=now()

**update_ticket(ticket_id: str, status: Literal["open", "in_progress", "resolved", "closed"] | None = None, priority: Literal["low", "medium", "high", "critical"] | None = None) -> str**
```
docstring: "Обновить статус или приоритет тикета"
```
- Автоматически обновляет updated_at

**add_ticket_message(ticket_id: str, sender: Literal["user", "assistant", "agent"], text: str) -> str**
```
docstring: "Добавить сообщение в тикет"
```
- Добавляет {sender, text, timestamp} в messages[]
- Обновляет updated_at

---

### 3. server.py — точка входа (минимальный)

```
from mcp_server.tools import mcp

if __name__ == "__main__":
    mcp.run()  # stdio transport по умолчанию
```

Вся логика — в tools.py. server.py только импортирует и запускает.

---

### 4. Тестовые данные

#### users.json (6 пользователей)

| id | name | email | plan | status |
|---|---|---|---|---|
| usr_001 | Алексей Петров | alex.petrov@example.com | pro | active |
| usr_002 | Мария Иванова | m.ivanova@example.com | enterprise | active |
| usr_003 | Дмитрий Козлов | d.kozlov@example.com | free | active |
| usr_004 | Елена Смирнова | e.smirnova@example.com | pro | suspended |
| usr_005 | Сергей Волков | s.volkov@example.com | free | churned |
| usr_006 | Анна Новикова | a.novikova@example.com | enterprise | active |

Все с полем registered_at (разные даты в 2025 году).

#### tickets.json (10 тикетов)

| id | user_id | subject | status | priority |
|---|---|---|---|---|
| tkt_001 | usr_001 | Не работает экспорт отчётов в PDF | open | high |
| tkt_002 | usr_001 | Вопрос по интеграции с Jira | in_progress | medium |
| tkt_003 | usr_002 | Ошибка при добавлении участников в проект | open | critical |
| tkt_004 | usr_002 | Запрос на расширение API-лимитов | resolved | low |
| tkt_005 | usr_003 | Как перейти на тариф Pro? | open | medium |
| tkt_006 | usr_003 | Не приходят email-уведомления | open | high |
| tkt_007 | usr_004 | Почему заблокирован аккаунт? | open | critical |
| tkt_008 | usr_006 | Настройка SSO для команды | in_progress | medium |
| tkt_009 | usr_001 | Медленная загрузка дашборда | closed | low |
| tkt_010 | usr_002 | Ошибка 500 при создании задачи | open | high |

У тикетов tkt_001, tkt_003, tkt_007 будет по 2-3 сообщения в messages[]. У остальных — пустой массив или 1 сообщение.

---

### 5. Порядок реализации

1. **storage.py** — JSONStorage (основа, от неё зависит всё)
2. **data/users.json + data/tickets.json** — тестовые данные
3. **tools.py** — FastMCP + 10 MCP-tools + инициализация storage
4. **server.py** — точка входа (2 строки)
5. **Тестирование** — запуск и проверка через MCP Inspector

### 6. Тестирование

Проверка работы MCP-сервера:

```
# Через mcp dev (MCP Inspector)
mcp dev mcp_server/server.py
```

**Что проверяем**:
- get_user("usr_001") → возвращает Алексея Петрова
- list_users(status="active") → 4 пользователя
- list_tickets(user_id="usr_001") → 3 тикета
- create_user("Тест", "test@test.com", "free") → новый usr_007
- update_ticket("tkt_005", status="in_progress") → статус изменён
- add_ticket_message("tkt_001", "assistant", "Мы работаем над решением") → сообщение добавлено
- get_user("usr_999") → сообщение "Пользователь не найден"
- delete_user("usr_005") → удаление подтверждено, повторный get → не найден

---

## Учтённые замечания из ревью

1. ~~register_tools() + @mcp.tool() несовместимы~~ → mcp создаётся в tools.py, server.py только импортирует
2. ~~Нет Literal типов~~ → все enum-параметры используют Literal для корректной JSON Schema
3. ~~encoding не указан~~ → явный encoding="utf-8" во всех файловых операциях
4. ~~threading.Lock() + asyncio~~ → Lock убран, tools синхронные, stdio = sequential
5. ~~Пути от cwd~~ → pathlib.Path(__file__).parent / "data"
6. ~~Нет docstrings~~ → обязательные docstrings на русском для каждого tool
7. ~~"python" в CMD~~ → будет sys.executable (учтено для этапа 4, config.py)
8. ~~Неатомарная запись~~ → temp file + os.replace()
9. ~~Нет разделения ошибок~~ → бизнес-ошибки (строка) vs инфра-ошибки (exception)
10. ~~Нет логирования~~ → logging в stderr

---

## Резюме

**Что получим**: автономный MCP-сервер на FastMCP, который можно запустить и протестировать независимо от остальных компонентов. 10 tools для CRUD пользователей и тикетов, JSON-хранилище, русскоязычные тестовые данные.

**Критерии успеха**:
- Сервер запускается через `python mcp_server/server.py` без ошибок
- Все 10 tools доступны с корректными описаниями и JSON Schema (Literal типы)
- JSON-файлы корректно читаются и записываются (utf-8, атомарная запись)
- Тестовые данные (6 пользователей, 10 тикетов) загружены и доступны
- Базовая валидация: несуществующий ID → понятная текстовая ошибка, инфра-ошибки → exception
- Логирование в stderr для отладки
