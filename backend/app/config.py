"""Local-only runtime configuration."""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
OLLAMA_MODEL = "qwen3.5:4b"
OLLAMA_CHAT_URL = "http://127.0.0.1:11434/api/chat"
