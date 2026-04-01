import os
import sys
from pathlib import Path

# Пути
BASE_DIR = Path(__file__).parent
KNOWLEDGE_DIR = BASE_DIR / "knowledge"
CHROMA_PATH = BASE_DIR / "chroma_data"
SESSIONS_DIR = BASE_DIR / "sessions"

# Кодировка (Windows по умолчанию cp1252)
ENCODING = "utf-8"

# Ollama
OLLAMA_BASE_URL = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434")
LLM_MODEL = os.environ.get("LLM_MODEL", "llama3.2")
EMBED_MODEL = os.environ.get("EMBED_MODEL", "nomic-embed-text")

# ChromaDB
CHROMA_COLLECTION = "knowledge"

# RAG
RAG_TOP_K = 3
RAG_DISTANCE_THRESHOLD = 0.6

# LLM
LLM_TEMPERATURE = 0.3
LLM_NUM_CTX = 8192

# MCP
MCP_SERVER_CMD = [sys.executable, str(BASE_DIR / "mcp_server" / "server.py")]
