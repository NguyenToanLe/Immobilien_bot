"""SMTP email sending for Bewerbung applications."""

from __future__ import annotations

import logging
import smtplib
import ssl
from email.message import EmailMessage
from pathlib import Path

from config import DEFAULT_ATTACHMENT, Config
from handlers.template_handler import render_cover_letter, split_subject_and_body

logger = logging.getLogger(__name__)


def resolve_recipient(config: Config, intended: str) -> str:
    """In test mode every message is redirected to TEST_RECIPIENT."""
    if config.test_mode and config.test_recipient:
        return config.test_recipient
    return intended


def send_bewerbung_email(
    config: Config,
    *,
    to_email: str,
    adresse_objekt: str,
    ansprechpartner: str,
    einzugsdatum: str,
    attachment_path: Path | None = None,
) -> str:
    """
    Render the cover letter and send it with the Bewerbungsmappe PDF attached.

    Returns the rendered message body for logging / Telegram confirmation.
    """
    rendered = render_cover_letter(
        adresse_objekt=adresse_objekt,
        ansprechpartner=ansprechpartner,
        einzugsdatum=einzugsdatum,
    )
    subject, body = split_subject_and_body(rendered)
    pdf_path = attachment_path or DEFAULT_ATTACHMENT

    actual_recipient = resolve_recipient(config, to_email)
    if actual_recipient != to_email:
        subject = f"[TEST] {subject}"
        body = (
            f"*** TESTMODUS – urspruenglicher Empfaenger: {to_email} ***\n\n{body}"
        )
        logger.warning("TEST_MODE active: redirecting %s -> %s", to_email, actual_recipient)

    if not pdf_path.exists():
        raise FileNotFoundError(
            f"Attachment not found: {pdf_path}. "
            "Run `uv run python scripts/generate_placeholder_pdf.py` first."
        )

    message = EmailMessage()
    message["From"] = config.smtp_from
    message["To"] = actual_recipient
    message["Subject"] = subject
    message.set_content(body)

    message.add_attachment(
        pdf_path.read_bytes(),
        maintype="application",
        subtype="pdf",
        filename=pdf_path.name,
    )

    context = ssl.create_default_context()
    logger.info("Sending Bewerbung email to %s via %s", actual_recipient, config.smtp_server)

    with smtplib.SMTP(config.smtp_server, config.smtp_port, timeout=60) as server:
        server.ehlo()
        server.starttls(context=context)
        server.ehlo()
        server.login(config.smtp_user, config.smtp_password)
        server.send_message(message)

    logger.info("Email sent successfully to %s", actual_recipient)
    return rendered
