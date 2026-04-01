import logging
from contextlib import AsyncExitStack, asynccontextmanager

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from api.routes_chat import router as chat_router
from api.routes_users import router as users_router
from assistant.llm import LLMService
from assistant.orchestrator import Orchestrator
from assistant.rag import RAGService
from assistant.session import SessionManager
from config import (
    BASE_DIR,
    CHROMA_COLLECTION,
    CHROMA_PATH,
    EMBED_MODEL,
    KNOWLEDGE_DIR,
    LLM_MODEL,
    LLM_NUM_CTX,
    LLM_TEMPERATURE,
    MCP_SERVER_CMD,
    OLLAMA_BASE_URL,
    SESSIONS_DIR,
)
from mcp_client.client import MCPClient

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with AsyncExitStack() as stack:
        # 1. Проверка Ollama
        async with httpx.AsyncClient(timeout=5.0) as client:
            try:
                resp = await client.get(f"{OLLAMA_BASE_URL}/api/tags")
                models = [m["name"] for m in resp.json().get("models", [])]
                if not any(m.split(":")[0] == LLM_MODEL.split(":")[0] for m in models):
                    logger.warning("Модель %s не найдена в Ollama", LLM_MODEL)
                if not any(m.split(":")[0] == EMBED_MODEL.split(":")[0] for m in models):
                    logger.warning("Модель %s не найдена в Ollama", EMBED_MODEL)
            except httpx.ConnectError:
                logger.error("Ollama не доступна по %s", OLLAMA_BASE_URL)
                raise

        # 2. RAGService
        rag = RAGService(OLLAMA_BASE_URL, EMBED_MODEL, str(CHROMA_PATH), CHROMA_COLLECTION)
        await rag.load_documents(KNOWLEDGE_DIR)
        stack.push_async_callback(rag.close)

        # 3. LLMService
        llm = LLMService(OLLAMA_BASE_URL, LLM_MODEL, LLM_TEMPERATURE, LLM_NUM_CTX)
        stack.push_async_callback(llm.close)

        # 4. MCPClient
        mcp = MCPClient(MCP_SERVER_CMD, cwd=str(BASE_DIR))
        await mcp.connect()
        stack.push_async_callback(mcp.close)

        # 5. SessionManager
        sessions = SessionManager(SESSIONS_DIR)

        # 6. Orchestrator
        orchestrator = Orchestrator(rag, llm, mcp, sessions)

        # 7. Сохранение в app.state
        app.state.orchestrator = orchestrator
        app.state.mcp = mcp
        app.state.sessions = sessions

        logger.info("Все компоненты инициализированы")
        yield


app = FastAPI(title="CloudPlan Support Assistant", lifespan=lifespan)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    if isinstance(exc, HTTPException):
        raise exc
    logger.exception("Unhandled exception")
    return JSONResponse(
        status_code=500,
        content={"detail": "Внутренняя ошибка сервера"},
    )


@app.get("/health")
async def health():
    return {"status": "ok"}


app.include_router(chat_router, prefix="/api")
app.include_router(users_router, prefix="/api")


@app.get("/")
async def index():
    return FileResponse(BASE_DIR / "web" / "index.html")
