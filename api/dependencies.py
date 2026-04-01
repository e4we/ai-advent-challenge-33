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
