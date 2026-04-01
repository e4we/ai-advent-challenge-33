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
        logger.exception("Failed to fetch users")
        raise HTTPException(status_code=503, detail="CRM недоступна")
