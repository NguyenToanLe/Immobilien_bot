"""Entry point for the Telegram Bewerbung bot."""

from __future__ import annotations

import logging
import sys

from telegram.ext import Application

from config import load_config
from handlers.telegram_handler import register_handlers


def main() -> None:
    logging.basicConfig(
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        level=logging.INFO,
    )
    # httpx logs full request URLs, which contain the bot token.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logger = logging.getLogger("house-bewerbung")

    try:
        config = load_config()
    except ValueError as exc:
        logger.error("%s", exc)
        sys.exit(1)

    application = (
        Application.builder()
        .token(config.telegram_bot_token)
        .build()
    )
    application.bot_data["config"] = config
    register_handlers(application)

    logger.info("Bot started. Listening for group/private messages…")
    application.run_polling(allowed_updates=["message", "callback_query"])


if __name__ == "__main__":
    main()
