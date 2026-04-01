from pydantic import BaseModel


class ChatRequest(BaseModel):
    user_id: str
    session_id: str | None = None
    message: str


class ChatResponse(BaseModel):
    session_id: str
    reply: str
    sources: list[str]


class SessionMessage(BaseModel):
    role: str
    content: str
    timestamp: str


class SessionHistory(BaseModel):
    session_id: str
    user_id: str
    created_at: str
    messages: list[SessionMessage]
