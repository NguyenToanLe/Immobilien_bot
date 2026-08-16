"""Load and validate application configuration from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = BASE_DIR / "templates"
ATTACHMENTS_DIR = BASE_DIR / "attachments"
COVER_LETTER_TEMPLATE = "cover_letter.j2"
DEFAULT_ATTACHMENT = ATTACHMENTS_DIR / "Bewerbungsmappe_Le_Do.pdf"

load_dotenv(BASE_DIR / ".env")


@dataclass(frozen=True)
class Config:
    telegram_bot_token: str
    smtp_server: str
    smtp_port: int
    smtp_user: str
    smtp_password: str
    smtp_from: str
    default_einzugsdatum: str
    test_mode: bool
    test_recipient: str
    scraper_headless: bool


def _require(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise ValueError(
            f"Missing required environment variable: {name}. "
            "Copy .env.example to .env and fill in the values."
        )
    return value


def _flag(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes", "y", "on"}


def load_config() -> Config:
    """Build a Config from the current environment."""
    telegram_bot_token = _require("TELEGRAM_BOT_TOKEN")
    smtp_user = _require("SMTP_USER")
    return Config(
        telegram_bot_token=telegram_bot_token,
        smtp_server=_require("SMTP_SERVER"),
        smtp_port=int(os.getenv("SMTP_PORT", "587")),
        smtp_user=smtp_user,
        smtp_password=_require("SMTP_PASSWORD"),
        smtp_from=os.getenv("SMTP_FROM", smtp_user).strip() or smtp_user,
        default_einzugsdatum=os.getenv("DEFAULT_EINZUGSDATUM", "sofort / nächstmöglich").strip(),
        test_mode=_flag("TEST_MODE", False),
        test_recipient=os.getenv("TEST_RECIPIENT", "").strip(),
        # IS24 blocks headless browsers, so scraping runs headed unless overridden.
        scraper_headless=_flag("SCRAPER_HEADLESS", False),
    )
