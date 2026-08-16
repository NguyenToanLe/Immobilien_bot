"""Handler package for Telegram, templates, email, and web automation."""

from handlers.email_handler import send_bewerbung_email
from handlers.scraper import scrape_listing
from handlers.template_handler import render_cover_letter
from handlers.web_handler import WebAutomationHandler

__all__ = [
    "render_cover_letter",
    "scrape_listing",
    "send_bewerbung_email",
    "WebAutomationHandler",
]
