import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from mcp.server.fastmcp import FastMCP

from mcp_server.storage import JSONStorage

logger = logging.getLogger(__name__)

mcp = FastMCP("CRM Support Server")

DATA_DIR = Path(__file__).parent / "data"
users_storage = JSONStorage(DATA_DIR / "users.json", id_prefix="usr")
tickets_storage = JSONStorage(DATA_DIR / "tickets.json", id_prefix="tkt")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json(data) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2)


# ── Users ──


@mcp.tool()
def get_user(user_id: str) -> str:
    """Получить профиль пользователя по ID"""
    user = users_storage.get_by_id(user_id)
    if user is None:
        return f"Пользователь {user_id} не найден"
    return _json(user)


@mcp.tool()
def list_users(
    status: Literal["active", "suspended", "churned"] | None = None,
) -> str:
    """Получить список пользователей. Опционально фильтр по статусу"""
    if status is not None:
        data = users_storage.filter_by(status=status)
    else:
        data = users_storage.read_all()
    return _json(data)


@mcp.tool()
def create_user(
    name: str,
    email: str,
    plan: Literal["free", "pro", "enterprise"] = "free",
) -> str:
    """Создать нового пользователя"""
    record = {
        "name": name,
        "email": email,
        "plan": plan,
        "status": "active",
        "registered_at": _now(),
    }
    created = users_storage.create(record)
    logger.info("Created user %s", created["id"])
    return _json(created)


@mcp.tool()
def update_user(
    user_id: str,
    name: str | None = None,
    email: str | None = None,
    plan: Literal["free", "pro", "enterprise"] | None = None,
    status: Literal["active", "suspended", "churned"] | None = None,
) -> str:
    """Обновить данные пользователя. Указывайте только изменяемые поля"""
    fields = {k: v for k, v in {"name": name, "email": email, "plan": plan, "status": status}.items() if v is not None}
    if not fields:
        return "Не указаны поля для обновления"
    updated = users_storage.update(user_id, fields)
    if updated is None:
        return f"Пользователь {user_id} не найден"
    logger.info("Updated user %s: %s", user_id, list(fields.keys()))
    return _json(updated)


@mcp.tool()
def delete_user(user_id: str) -> str:
    """Удалить пользователя по ID"""
    if users_storage.delete(user_id):
        logger.info("Deleted user %s", user_id)
        return f"Пользователь {user_id} удалён"
    return f"Пользователь {user_id} не найден"


# ── Tickets ──


@mcp.tool()
def get_ticket(ticket_id: str) -> str:
    """Получить тикет по ID, включая историю сообщений"""
    ticket = tickets_storage.get_by_id(ticket_id)
    if ticket is None:
        return f"Тикет {ticket_id} не найден"
    return _json(ticket)


@mcp.tool()
def list_tickets(
    user_id: str | None = None,
    status: Literal["open", "in_progress", "resolved", "closed"] | None = None,
) -> str:
    """Получить список тикетов. Опционально фильтр по user_id и/или статусу"""
    data = tickets_storage.filter_by(user_id=user_id, status=status)
    return _json(data)


@mcp.tool()
def create_ticket(
    user_id: str,
    subject: str,
    description: str,
    priority: Literal["low", "medium", "high", "critical"] = "medium",
) -> str:
    """Создать новый тикет для пользователя"""
    if users_storage.get_by_id(user_id) is None:
        return f"Пользователь {user_id} не найден — невозможно создать тикет"
    now = _now()
    record = {
        "user_id": user_id,
        "subject": subject,
        "description": description,
        "status": "open",
        "priority": priority,
        "messages": [],
        "created_at": now,
        "updated_at": now,
    }
    created = tickets_storage.create(record)
    logger.info("Created ticket %s for user %s", created["id"], user_id)
    return _json(created)


@mcp.tool()
def update_ticket(
    ticket_id: str,
    status: Literal["open", "in_progress", "resolved", "closed"] | None = None,
    priority: Literal["low", "medium", "high", "critical"] | None = None,
) -> str:
    """Обновить статус или приоритет тикета"""
    fields = {k: v for k, v in {"status": status, "priority": priority}.items() if v is not None}
    if not fields:
        return "Не указаны поля для обновления"
    fields["updated_at"] = _now()
    updated = tickets_storage.update(ticket_id, fields)
    if updated is None:
        return f"Тикет {ticket_id} не найден"
    logger.info("Updated ticket %s: %s", ticket_id, list(fields.keys()))
    return _json(updated)


@mcp.tool()
def add_ticket_message(
    ticket_id: str,
    sender: Literal["user", "assistant", "agent"],
    text: str,
) -> str:
    """Добавить сообщение в тикет"""
    ticket = tickets_storage.get_by_id(ticket_id)
    if ticket is None:
        return f"Тикет {ticket_id} не найден"

    message = {"sender": sender, "text": text, "timestamp": _now()}
    ticket["messages"].append(message)
    now = _now()
    tickets_storage.update(ticket_id, {"messages": ticket["messages"], "updated_at": now})
    logger.info("Added message to ticket %s from %s", ticket_id, sender)
    return _json(message)
