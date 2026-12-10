import os
from getpass import getuser
from pathlib import Path

from dotenv import dotenv_values, load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROJECT_ENV = PROJECT_ROOT / ".env"
load_dotenv(PROJECT_ENV)
PROJECT_ENV_VALUES = dotenv_values(PROJECT_ENV)


def get_database_config() -> dict[str, str | int]:
    config: dict[str, str | int] = {
        "dbname": (
            PROJECT_ENV_VALUES.get("DB_NAME")
            or os.getenv("DB_NAME", "cs439_ai_roi")
        ),
        "user": os.getenv("DB_USER") or getuser(),
        "host": os.getenv("DB_HOST", "localhost"),
        "port": int(os.getenv("DB_PORT", "5432")),
    }
    password = os.getenv("DB_PASSWORD")
    if password:
        config["password"] = password
    return config


def get_sec_headers() -> dict[str, str]:
    user_agent = os.getenv("SEC_USER_AGENT", "").strip()
    if not user_agent or "@" not in user_agent:
        raise RuntimeError(
            "Set SEC_USER_AGENT in the project .env file to identify the project "
            "and provide a valid contact email."
        )
    return {"User-Agent": user_agent}
