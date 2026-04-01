from fastapi import APIRouter, Depends, HTTPException

from api.dependencies import get_orchestrator, get_sessions
from assistant.models import ChatRequest, ChatResponse, SessionHistory
from assistant.orchestrator import Orchestrator
from assistant.session import SessionManager

router = APIRouter(tags=["chat"])


# response_model — FastAPI автоматически валидирует и сериализует ответ по этой модели.
# Depends(get_orchestrator) — FastAPI сам вызовет функцию-зависимость и подставит результат.
@router.post("/chat", response_model=ChatResponse)
async def chat(
    body: ChatRequest,
    orchestrator: Orchestrator = Depends(get_orchestrator),
):
    """Отправить сообщение ассистенту"""
    # Валидация на уровне API — очищаем пробелы до передачи в бизнес-логику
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
