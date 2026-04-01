# Паттерн Dependency Injection (DI) в FastAPI.
# Сервисы создаются один раз при старте приложения (main.py → lifespan)
# и сохраняются в app.state. Эти функции извлекают их оттуда.
# FastAPI вызывает нужную функцию автоматически, когда эндпоинт
# объявляет параметр через Depends(get_...).
# Это позволяет легко подменять зависимости в тестах.

from fastapi import Request

from assistant.orchestrator import Orchestrator
from assistant.session import SessionManager
from mcp_client.client import MCPClient


def get_orchestrator(request: Request) -> Orchestrator:
    return request.app.state.orchestrator


def get_mcp(request: Request) -> MCPClient:
    return request.app.state.mcp


def get_sessions(request: Request) -> SessionManager:
    return request.app.state.sessions
