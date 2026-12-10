import os
from pathlib import Path

from dotenv import dotenv_values, load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROJECT_ENV = PROJECT_ROOT / ".env"
load_dotenv(PROJECT_ENV)
PROJECT_ENV_VALUES = dotenv_values(PROJECT_ENV)


def get_database_path() -> Path:
    configured_path = (
        os.getenv("DB_PATH")
        or PROJECT_ENV_VALUES.get("DB_PATH")
    )
    if configured_path:
        path = Path(configured_path).expanduser()
        if not path.is_absolute():
            path = PROJECT_ROOT / path
    else:
        path = PROJECT_ROOT / "data" / "analysis.sqlite3"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def get_database_config() -> dict[str, str | int]:
    """Compatibility helper for code that expects a database configuration."""
    return {"path": str(get_database_path())}


def get_sec_headers() -> dict[str, str]:
    user_agent = os.getenv("SEC_USER_AGENT", "").strip()
    if not user_agent or "@" not in user_agent:
        raise RuntimeError(
            "Set SEC_USER_AGENT in the project .env file to identify the project "
            "and provide a valid contact email."
        )
    return {"User-Agent": user_agent}
