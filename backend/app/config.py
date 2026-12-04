"""All settings come from environment variables (a local .env is loaded if present)."""

import os
import secrets

from dotenv import load_dotenv

load_dotenv()


def _int(name: str, default: int) -> int:
    return int(os.getenv(name, default))


def database_url() -> str:
    url = os.getenv("DATABASE_URL", "sqlite:///./orders.db")
    # Render hands out postgres://...; SQLAlchemy wants an explicit driver.
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


# shortcut: a random secret when unset means tokens die on restart; fine for local dev, Render sets JWT_SECRET.
JWT_SECRET = os.getenv("JWT_SECRET") or secrets.token_urlsafe(32)
JWT_MINUTES = _int("JWT_MINUTES", 60)
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5")
LLM_TIMEOUT_S = _int("LLM_TIMEOUT_S", 60)
MAX_UPLOAD_MB = _int("MAX_UPLOAD_MB", 10)
MAX_PAGES = _int("MAX_PAGES", 50)
USER_DAILY_UPLOADS = _int("USER_DAILY_UPLOADS", 20)
GLOBAL_DAILY_UPLOADS = _int("GLOBAL_DAILY_UPLOADS", 200)

# Render sets RENDER_GIT_COMMIT; /health reports it so a deploy can be matched to a commit.
VERSION = os.getenv("RENDER_GIT_COMMIT", "dev")[:7]
