# Этап 6: Веб-интерфейс

## Общее описание

Одностраничное веб-приложение (HTML + встроенный CSS + JS, без сборщиков) с интерфейсом чата. Выбор пользователя из dropdown, отправка сообщений, отображение ответов ассистента с источниками. Мобильная адаптация, экранирование HTML, accessibility.

## Что создаём

### Файлы
- `web/index.html` — веб-чат (HTML + CSS + JS в одном файле)

### Зависимости
- Этап 5 (работающий REST API)

---

## Подробный план реализации

### 1. Структура HTML

```html
<!DOCTYPE html>
<html lang="ru">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>CloudPlan Support</title>
    <style>/* встроенный CSS */</style>
</head>
<body>
    <header>CloudPlan Support</header>

    <main>
        <div id="setup">
            <label for="user-select">Выберите пользователя:</label>
            <select id="user-select" aria-label="Выбор пользователя"></select>
            <button id="start-btn">Начать чат</button>
        </div>

        <div id="chat" hidden>
            <div id="chat-header">
                <span id="chat-user-info"></span>
                <button id="switch-btn">Сменить пользователя</button>
            </div>
            <div id="messages" role="log" aria-live="polite"></div>
            <form id="chat-form">
                <input type="text" id="message-input"
                       placeholder="Задайте вопрос..."
                       autocomplete="off"
                       aria-label="Сообщение">
                <button type="submit" aria-label="Отправить">Отправить</button>
            </form>
        </div>
    </main>

    <script>/* встроенный JS */</script>
</body>
</html>
```

**Семантика и a11y**:
- `<main>` оборачивает контент
- `<label for="user-select">` для dropdown
- `role="log"` + `aria-live="polite"` на #messages — скринридер объявляет новые сообщения
- `aria-label` на input и кнопках
- `id="chat-form"` вместо `#input` (конфликт имён)

### 2. CSS (встроенный)

```css
/* Общее */
*, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }
body {
    font-family: system-ui, -apple-system, sans-serif;
    background: #f5f5f5;
    color: #333;
}

/* Layout */
main {
    max-width: 800px;
    margin: 0 auto;
    height: 100dvh;          /* dynamic viewport — корректно на iOS */
    height: 100vh;            /* фоллбэк для старых браузеров */
    display: flex;
    flex-direction: column;
}

header {
    padding: 12px 16px;
    background: #1a73e8;
    color: white;
    font-size: 1.1em;
    font-weight: 600;
    flex-shrink: 0;
}

/* Setup */
#setup {
    padding: 40px 20px;
    text-align: center;
    flex-grow: 1;
    display: flex;
    flex-direction: column;
    justify-content: center;
    gap: 12px;
}
#setup label { font-size: 1em; color: #555; }
#setup select {
    width: 100%;
    padding: 10px;
    border-radius: 8px;
    border: 1px solid #ccc;
    font-size: 1em;
}
#start-btn {
    padding: 10px 24px;
    background: #1a73e8;
    color: white;
    border: none;
    border-radius: 8px;
    cursor: pointer;
    font-size: 1em;
}

/* Chat */
#chat {
    flex-grow: 1;
    display: flex;
    flex-direction: column;
    min-height: 0;             /* важно для flex overflow */
}

#chat-header {
    padding: 8px 16px;
    background: white;
    border-bottom: 1px solid #e0e0e0;
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-shrink: 0;
}

#messages {
    flex-grow: 1;
    overflow-y: auto;
    padding: 16px;
    display: flex;
    flex-direction: column;
    gap: 12px;
}

/* Пузырьки */
.message {
    max-width: 75%;
    padding: 10px 14px;
    border-radius: 12px;
    line-height: 1.4;
    word-wrap: break-word;
}
.message.user {
    align-self: flex-end;
    background: #1a73e8;
    color: white;
}
.message.assistant {
    align-self: flex-start;
    background: white;
    border: 1px solid #e0e0e0;
}

/* Источники */
.sources {
    font-size: 0.75em;
    color: #888;
    margin-top: 4px;
    align-self: flex-start;
}

/* Индикатор загрузки */
.loading-indicator {
    align-self: flex-start;
    background: white;
    border: 1px solid #e0e0e0;
    padding: 10px 14px;
    border-radius: 12px;
}
.loading-timer {
    font-size: 0.8em;
    color: #888;
}

/* Форма ввода */
#chat-form {
    padding: 12px 16px;
    background: white;
    border-top: 1px solid #e0e0e0;
    display: flex;
    gap: 8px;
    flex-shrink: 0;
}
#message-input {
    flex-grow: 1;
    padding: 10px 14px;
    border: 1px solid #ccc;
    border-radius: 20px;
    font-size: 1em;
    outline: none;
}
#chat-form button {
    padding: 10px 20px;
    background: #1a73e8;
    color: white;
    border: none;
    border-radius: 20px;
    cursor: pointer;
}
#chat-form button:disabled {
    background: #ccc;
    cursor: not-allowed;
}

/* Мобильная адаптация */
@media (max-width: 600px) {
    .message { max-width: 85%; }
    #chat-form { padding: 8px; }
    #message-input { padding: 8px 12px; }
    header { font-size: 1em; padding: 10px 12px; }
}
```

**Ключевые решения**:
- `100dvh` + `100vh` фоллбэк — корректно на iOS Safari
- `min-height: 0` на #chat — fix для flex overflow
- `flex-shrink: 0` на header, chat-header, form — не сжимаются
- Медиа-запрос 600px — мобильная адаптация

### 3. JavaScript (встроенный)

#### Состояние

```javascript
const state = {
    userId: null,
    sessionId: null,
    users: [],
    isLoading: false,
    abortController: null,    // AbortController для отмены fetch
    loadingTimer: null,        // интервал таймера загрузки
    loadingSeconds: 0,
};
```

#### Утилиты

```javascript
function escapeHtml(text) {
    // Экранирование HTML-сущностей — защита от XSS
    const div = document.createElement("div");
    div.textContent = text;
    return div.innerHTML;
}

function formatReply(text) {
    // Экранирование + замена \n на <br>
    return escapeHtml(text).replace(/\n/g, "<br>");
}

function isScrolledToBottom(container) {
    // Проверка: пользователь внизу контейнера?
    return container.scrollHeight - container.scrollTop - container.clientHeight < 50;
}
```

#### Основные функции

**init()** — DOMContentLoaded
```javascript
async function init() {
    try {
        const resp = await fetch("/api/users");
        if (!resp.ok) throw new Error();
        state.users = await resp.json();
        const select = document.getElementById("user-select");
        state.users.forEach(user => {
            const opt = document.createElement("option");
            opt.value = user.id;
            opt.textContent = `${user.name} (${user.plan}) — ${user.email}`;
            select.appendChild(opt);
        });
    } catch {
        // Показать ошибку в #setup
        document.getElementById("setup").innerHTML +=
            '<p style="color:red">Не удалось загрузить пользователей. Проверьте что сервер запущен.</p>';
    }
}
```

**startChat()** — начало чата
```javascript
function startChat() {
    const select = document.getElementById("user-select");
    state.userId = select.value;
    state.sessionId = null;
    const user = state.users.find(u => u.id === state.userId);

    document.getElementById("setup").hidden = true;
    document.getElementById("chat").hidden = false;
    document.getElementById("chat-user-info").textContent =
        `${user.name} (${user.plan})`;
    document.getElementById("messages").innerHTML = "";

    // Приветствие
    addMessage("assistant", `Здравствуйте, ${user.name}! Чем могу помочь?`);

    // Фокус на поле ввода
    document.getElementById("message-input").focus();
}
```

**sendMessage()** — отправка
```javascript
async function sendMessage() {
    if (state.isLoading) return;  // защита от двойной отправки

    const input = document.getElementById("message-input");
    const text = input.value.trim();
    if (!text) return;

    input.value = "";
    addMessage("user", text);
    setLoading(true);

    // AbortController для отмены
    state.abortController = new AbortController();

    try {
        const resp = await fetch("/api/chat", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({
                user_id: state.userId,
                session_id: state.sessionId,
                message: text,
            }),
            signal: state.abortController.signal,
        });

        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        const data = await resp.json();

        state.sessionId = data.session_id;
        addMessage("assistant", data.reply, data.sources);
    } catch (err) {
        if (err.name === "AbortError") return;  // отмена — не ошибка
        addMessage("assistant", "Произошла ошибка. Попробуйте ещё раз.");
    } finally {
        setLoading(false);
        state.abortController = null;
        input.focus();
    }
}
```

**setLoading(isLoading)** — управление индикатором
```javascript
function setLoading(loading) {
    state.isLoading = loading;
    const input = document.getElementById("message-input");
    const btn = document.querySelector("#chat-form button");

    input.disabled = loading;
    btn.disabled = loading;

    if (loading) {
        state.loadingSeconds = 0;
        // Добавить пузырёк с таймером
        const el = document.createElement("div");
        el.className = "message assistant loading-indicator";
        el.id = "loading-bubble";
        el.setAttribute("role", "status");
        el.innerHTML = 'Генерация ответа... <span class="loading-timer">0с</span>';
        document.getElementById("messages").appendChild(el);
        scrollToBottom();

        // Обновлять таймер каждую секунду
        state.loadingTimer = setInterval(() => {
            state.loadingSeconds++;
            const timer = document.querySelector(".loading-timer");
            if (timer) timer.textContent = state.loadingSeconds + "с";
        }, 1000);
    } else {
        // Удалить индикатор
        clearInterval(state.loadingTimer);
        const bubble = document.getElementById("loading-bubble");
        if (bubble) bubble.remove();
    }
}
```

**addMessage(role, text, sources)** — добавление пузырька
```javascript
function addMessage(role, text, sources) {
    const container = document.getElementById("messages");
    const wasAtBottom = isScrolledToBottom(container);

    const el = document.createElement("div");
    el.className = `message ${role}`;
    el.innerHTML = formatReply(text);  // экранирование + <br>
    container.appendChild(el);

    // Источники (только для assistant, если есть)
    if (role === "assistant" && sources && sources.length > 0) {
        const srcEl = document.createElement("div");
        srcEl.className = "sources";
        srcEl.textContent = "Источники: " + sources.join(", ");
        container.appendChild(srcEl);
    }

    // Скролл вниз только если пользователь был внизу
    if (wasAtBottom) scrollToBottom();
}

function scrollToBottom() {
    const container = document.getElementById("messages");
    container.scrollTop = container.scrollHeight;
}
```

**switchUser()** — смена пользователя
```javascript
function switchUser() {
    // Отмена текущего fetch если есть
    if (state.abortController) {
        state.abortController.abort();
    }
    setLoading(false);

    state.userId = null;
    state.sessionId = null;

    document.getElementById("chat").hidden = true;
    document.getElementById("setup").hidden = false;
}
```

#### Обработчики событий

```javascript
document.addEventListener("DOMContentLoaded", init);
document.getElementById("start-btn").addEventListener("click", startChat);
document.getElementById("switch-btn").addEventListener("click", switchUser);
document.getElementById("chat-form").addEventListener("submit", (e) => {
    e.preventDefault();
    sendMessage();
});
```

---

### 4. Порядок реализации

1. **HTML-каркас** — структура, meta viewport, семантика, a11y-атрибуты
2. **CSS** — layout (flex, dvh), пузырьки, индикатор, мобильная адаптация
3. **JS: состояние + утилиты** — escapeHtml, formatReply, isScrolledToBottom
4. **JS: init() + startChat()** — загрузка пользователей, начало чата
5. **JS: sendMessage() + setLoading()** — отправка, AbortController, таймер
6. **JS: addMessage() + switchUser()** — рендеринг, смена пользователя
7. **Тестирование** — полный флоу в браузере

### 5. Тестирование

Открыть `http://localhost:8000` в браузере.

**Сценарий 1: Основной флоу**
1. Страница загружается, dropdown заполнен
2. Выбрать "Алексей Петров (pro)" → "Начать чат"
3. Приветствие + фокус на input
4. Ввести "Какие тарифы есть?" → Enter
5. Пузырёк пользователя, индикатор с таймером "Генерация ответа... Xs"
6. Ответ с источниками

**Сценарий 2: Длинный диалог**
1. Несколько вопросов подряд
2. Прокрутить вверх — новые сообщения НЕ сбрасывают позицию
3. Прокрутить вниз — auto-scroll возобновляется

**Сценарий 3: Смена пользователя**
1. Во время ожидания ответа → "Сменить пользователя"
2. Fetch отменяется (AbortController), чат очищается
3. Выбрать другого → новая сессия

**Сценарий 4: Безопасность**
1. Ввести `<script>alert(1)</script>` — должно отобразиться как текст, не выполниться
2. Ответ LLM с markdown (`**жирный**`, списки) — отображается как plain text с переносами

**Сценарий 5: Мобильный**
1. Открыть на телефоне или в DevTools responsive mode
2. Форма ввода видна, пузырьки адаптируются

**Что проверяем**:
- Dropdown из API, выбор пользователя
- Пузырьки user/assistant, источники
- Индикатор с таймером при ожидании
- Input блокируется, защита от двойной отправки
- AbortController при смене пользователя
- Экранирование HTML (XSS-защита)
- Умный auto-scroll (не сбрасывает при чтении истории)
- aria-live на #messages, role="status" на индикаторе
- Мобильная адаптация (dvh, медиа-запросы)

---

## Учтённые замечания из ревью

1. ~~Нет meta viewport~~ → `<meta name="viewport" content="width=device-width, initial-scale=1">`
2. ~~100vh обрезка на iOS~~ → `100dvh` с фоллбэком на `100vh`
3. ~~Нет AbortController~~ → AbortController, отмена при switchUser()
4. ~~XSS через innerHTML~~ → escapeHtml() + formatReply() (экранирование + `\n` → `<br>`)
5. ~~Нет aria-live~~ → `role="log"` + `aria-live="polite"` на #messages
6. ~~Auto-scroll сбрасывает~~ → isScrolledToBottom(), скролл только если внизу
7. ~~Индикатор без таймера~~ → "Генерация ответа... Xs" с обновлением каждую секунду
8. ~~#input плохое имя~~ → `#chat-form`
9. ~~Нет label для select~~ → `<label for="user-select">`
10. ~~Нет медиа-запросов~~ → `@media (max-width: 600px)`

---

## Резюме

**Что получим**: готовый веб-интерфейс для ассистента CloudPlan — мобильно-адаптивный, с XSS-защитой, accessibility и корректным UX при долгой генерации.

**Критерии успеха**:
- Страница на http://localhost:8000, один файл без зависимостей
- Dropdown из GET /api/users
- Пузырьки user/assistant, источники, таймер загрузки
- XSS-защита (escapeHtml)
- AbortController при смене пользователя
- Умный auto-scroll
- aria-live, role="log", role="status"
- Мобильная адаптация (dvh, медиа-запросы)
- Блокировка input при ожидании
