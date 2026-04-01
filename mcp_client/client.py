import json
import logging
import os
from contextlib import AsyncExitStack
from pathlib import Path
from typing import Self

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

logger = logging.getLogger(__name__)


class MCPError(Exception):
    pass


class MCPClient:
    def __init__(self, server_cmd: list[str], cwd: str | Path | None = None) -> None:
        self._server_cmd = server_cmd
        self._cwd = cwd
        self._exit_stack: AsyncExitStack | None = None
        self._session: ClientSession | None = None

    async def connect(self) -> None:
        self._exit_stack = AsyncExitStack()
        try:
            env = os.environ.copy()
            if self._cwd:
                pythonpath = str(self._cwd)
                existing = env.get("PYTHONPATH", "")
                env["PYTHONPATH"] = f"{pythonpath}{os.pathsep}{existing}" if existing else pythonpath
            params = StdioServerParameters(
                command=self._server_cmd[0],
                args=self._server_cmd[1:],
                cwd=self._cwd,
                env=env,
            )
            read, write = await self._exit_stack.enter_async_context(
                stdio_client(params)
            )
            self._session = await self._exit_stack.enter_async_context(
                ClientSession(read, write)
            )
            await self._session.initialize()

            tools_result = await self._session.list_tools()
            tool_names = [t.name for t in tools_result.tools]
            logger.info("MCP подключён, tools: %s", tool_names)
        except Exception:
            await self._exit_stack.aclose()
            self._exit_stack = None
            self._session = None
            raise

    async def call_tool(self, tool_name: str, arguments: dict) -> str:
        if self._session is None:
            raise MCPError("MCP клиент не подключён")

        filtered_args = {k: v for k, v in arguments.items() if v is not None}
        result = await self._session.call_tool(tool_name, filtered_args)

        if not result.content:
            raise MCPError("MCP server returned empty content")
        if result.isError:
            raise MCPError(result.content[0].text)

        return result.content[0].text

    async def get_user(self, user_id: str) -> dict | None:
        try:
            text = await self.call_tool("get_user", {"user_id": user_id})
            return json.loads(text)
        except MCPError:
            return None
        except json.JSONDecodeError:
            logger.warning("Невалидный JSON от get_user")
            return None

    async def list_users(self, filter_status: str | None = None) -> list[dict]:
        try:
            text = await self.call_tool("list_users", {"filter_status": filter_status})
            return json.loads(text)
        except (MCPError, json.JSONDecodeError):
            logger.warning("Ошибка при получении пользователей")
            return []

    async def list_tickets(
        self, user_id: str | None = None, status: str | None = None
    ) -> list[dict]:
        try:
            text = await self.call_tool(
                "list_tickets", {"user_id": user_id, "status": status}
            )
            return json.loads(text)
        except (MCPError, json.JSONDecodeError):
            logger.warning("Ошибка при получении тикетов")
            return []

    async def close(self) -> None:
        if self._exit_stack is not None:
            await self._exit_stack.aclose()
            self._exit_stack = None
            self._session = None

    async def __aenter__(self) -> Self:
        await self.connect()
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.close()
