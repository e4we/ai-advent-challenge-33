from pydantic import BaseModel

# ── Модели API-контракта ──
# Pydantic автоматически валидирует входящие данные и сериализует ответы.
# Разделение на Request/Response позволяет менять внутреннюю логику,
# не ломая API для клиентов.


class ChatRequest(BaseModel):
    user_id: str
    # None означает «создать новую сессию», иначе — продолжить существующую
    session_id: str | None = None
    message: str


class ChatResponse(BaseModel):
    session_id: str
    reply: str
    sources: list[str]


# ── Модели истории сессий ──
# Отдельные модели для эндпоинта GET /chat/history —
# включают timestamp и метаданные, которых нет в API чата.


class SessionMessage(BaseModel):
    role: str
    content: str
    timestamp: str


class SessionHistory(BaseModel):
    session_id: str
    user_id: str
    created_at: str
    messages: list[SessionMessage]
