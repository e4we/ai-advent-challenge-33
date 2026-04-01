import logging

from fastapi import APIRouter, Depends, HTTPException

from api.dependencies import get_mcp
from mcp_client.client import MCPClient

logger = logging.getLogger(__name__)

router = APIRouter(tags=["users"])


@router.get("/users")
async def list_users(
    mcp: MCPClient = Depends(get_mcp),
):
    """Список пользователей (для dropdown в UI)"""
    try:
        return await mcp.list_users()
    except Exception:
        # Graceful degradation: MCP-сервер может быть недоступен,
        # но это не должно ронять всё приложение — возвращаем 503.
        # logger.exception (а не .error) — чтобы в лог попал полный traceback
        logger.exception("Failed to fetch users")
        raise HTTPException(status_code=503, detail="CRM недоступна")
