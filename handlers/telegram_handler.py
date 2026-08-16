"""Telegram bot handlers for interactive Bewerbung workflows."""

from __future__ import annotations

import asyncio
import logging

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

from config import Config
from handlers.email_handler import resolve_recipient, send_bewerbung_email
from handlers.parser import ListingInfo, looks_like_email, parse_listing_text
from handlers.scraper import scrape_listing
from handlers.template_handler import render_cover_letter

logger = logging.getLogger(__name__)

# Conversation states
(
    WAITING_FOR_LISTING,
    WAITING_FOR_ADDRESS,
    WAITING_FOR_CONTACT,
    WAITING_FOR_EMAIL,
    WAITING_FOR_EINZUG,
    WAITING_FOR_EDIT_FIELD,
    WAITING_FOR_EDIT_VALUE,
    CONFIRMING,
) = range(8)

CALLBACK_SEND = "bewerbung:send"
CALLBACK_EDIT = "bewerbung:edit"
CALLBACK_CANCEL = "bewerbung:cancel"
CALLBACK_EDIT_ADDRESS = "bewerbung:edit:adresse_objekt"
CALLBACK_EDIT_CONTACT = "bewerbung:edit:ansprechpartner"
CALLBACK_EDIT_EMAIL = "bewerbung:edit:recipient_email"
CALLBACK_EDIT_EINZUG = "bewerbung:edit:einzugsdatum"

FIELD_LABELS = {
    "adresse_objekt": "Adresse der Wohnung",
    "ansprechpartner": "Name des Ansprechpartners / Vermieters",
    "recipient_email": "E-Mail-Adresse des Empfängers",
    "einzugsdatum": "Gewünschtes Einzugsdatum",
}


def _get_listing(context: ContextTypes.DEFAULT_TYPE) -> ListingInfo:
    listing = context.user_data.get("listing")
    if listing is None:
        listing = ListingInfo()
        context.user_data["listing"] = listing
    return listing


def _action_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("Gửi Email", callback_data=CALLBACK_SEND),
                InlineKeyboardButton("Chỉnh sửa", callback_data=CALLBACK_EDIT),
                InlineKeyboardButton("Hủy", callback_data=CALLBACK_CANCEL),
            ]
        ]
    )


def _edit_field_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("Adresse", callback_data=CALLBACK_EDIT_ADDRESS)],
            [InlineKeyboardButton("Ansprechpartner", callback_data=CALLBACK_EDIT_CONTACT)],
            [InlineKeyboardButton("E-Mail", callback_data=CALLBACK_EDIT_EMAIL)],
            [InlineKeyboardButton("Einzugsdatum", callback_data=CALLBACK_EDIT_EINZUG)],
            [InlineKeyboardButton("Hủy", callback_data=CALLBACK_CANCEL)],
        ]
    )


def _format_preview(listing: ListingInfo, config: Config | None = None) -> str:
    letter = render_cover_letter(
        adresse_objekt=listing.adresse_objekt or "—",
        ansprechpartner=listing.ansprechpartner or "—",
        einzugsdatum=listing.einzugsdatum or "—",
    )
    # Telegram messages have a 4096 char limit; keep a safe margin.
    if len(letter) > 2800:
        letter = letter[:2800] + "\n…"

    meta_lines = [
        "<b>Bewerbung – Vorschau</b>",
        f"<b>Adresse:</b> {listing.adresse_objekt or '—'}",
        f"<b>Ansprechpartner:</b> {listing.ansprechpartner or '—'}",
        f"<b>E-Mail:</b> {listing.recipient_email or '—'}",
        f"<b>Einzug:</b> {listing.einzugsdatum or '—'}",
    ]
    if listing.source_url:
        meta_lines.append(f"<b>Quelle:</b> {listing.source_url}")

    if config and config.test_mode and config.test_recipient:
        meta_lines.append(
            f"<b>TESTMODUS:</b> Versand geht an {config.test_recipient}, "
            "nicht an den Vermieter."
        )

    return "\n".join(meta_lines) + "\n\n<pre>" + _escape_pre(letter) + "</pre>"


def _escape_pre(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


async def _ask_next_missing(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> int:
    listing = _get_listing(context)
    config: Config = context.application.bot_data["config"]

    # In test mode nothing reaches a landlord, so the test inbox stands in for
    # the portal address we could not scrape.
    if config.test_mode and config.test_recipient and not listing.recipient_email:
        listing.recipient_email = config.test_recipient

    missing = listing.refresh_missing()

    # Preview is allowed once address + contact exist; email can be asked at send time.
    if listing.is_complete_for_preview():
        if not listing.einzugsdatum:
            listing.einzugsdatum = config.default_einzugsdatum

        text = _format_preview(listing, config)
        target = update.effective_message
        if target is None:
            return CONFIRMING
        await target.reply_text(
            text,
            parse_mode=ParseMode.HTML,
            reply_markup=_action_keyboard(),
            disable_web_page_preview=True,
        )
        return CONFIRMING

    field = missing[0]
    prompts = {
        "adresse_objekt": (
            "Ich konnte keine Adresse finden.\n"
            "Bitte sende die Wohnungsadresse "
            "(z.B. <code>Musterstraße 12, 80331 München</code>)."
        ),
        "ansprechpartner": (
            "Bitte nenne den Ansprechpartner / Vermieter "
            "(z.B. <code>Müller</code> oder <code>Frau Schmidt</code>)."
        ),
        "recipient_email": (
            "Bitte sende die E-Mail-Adresse des Empfängers."
        ),
        "einzugsdatum": (
            "Ab wann möchtet ihr einziehen? "
            "(z.B. <code>01.10.2026</code> oder <code>sofort</code>)."
        ),
    }
    state_map = {
        "adresse_objekt": WAITING_FOR_ADDRESS,
        "ansprechpartner": WAITING_FOR_CONTACT,
        "recipient_email": WAITING_FOR_EMAIL,
        "einzugsdatum": WAITING_FOR_EINZUG,
    }

    target = update.effective_message
    if target is not None:
        await target.reply_text(prompts[field], parse_mode=ParseMode.HTML)
    return state_map[field]


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.clear()
    await update.effective_message.reply_text(
        "Hallo! Sende mir einen Wohnungs-Link oder den Listing-Text.\n\n"
        "Ich extrahiere Adresse und Ansprechpartner, frage fehlende Infos nach "
        "und zeige dann die Buttons: <b>Gửi Email</b> | <b>Chỉnh sửa</b> | <b>Hủy</b>.\n\n"
        "Befehle: /start /cancel /help",
        parse_mode=ParseMode.HTML,
    )
    return WAITING_FOR_LISTING


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(
        "Workflow:\n"
        "1. Listing-URL oder Text senden\n"
        "2. Fehlende Felder ergänzen\n"
        "3. Vorschau prüfen\n"
        "4. <b>Gửi Email</b> zum Versenden, <b>Chỉnh sửa</b> zum Ändern, "
        "<b>Hủy</b> zum Abbrechen",
        parse_mode=ParseMode.HTML,
    )


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.clear()
    if update.callback_query:
        await update.callback_query.answer("Abgebrochen")
        await update.callback_query.edit_message_reply_markup(reply_markup=None)
        await update.effective_message.reply_text("Vorgang abgebrochen. Sende /start für eine neue Bewerbung.")
    else:
        await update.effective_message.reply_text("Vorgang abgebrochen. Sende /start für eine neue Bewerbung.")
    return ConversationHandler.END


async def receive_listing(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    config: Config = context.application.bot_data["config"]
    text = (update.effective_message.text or "").strip()
    if not text:
        await update.effective_message.reply_text("Bitte sende Text oder eine URL.")
        return WAITING_FOR_LISTING

    listing = parse_listing_text(text, default_einzugsdatum=config.default_einzugsdatum)
    context.user_data["listing"] = listing

    if listing.source_url and not listing.is_complete_for_preview():
        await _scrape_into_listing(update, context, listing, config)

    summary_bits = []
    if listing.source_url:
        summary_bits.append(f"URL erkannt: {listing.source_url}")
    if listing.adresse_objekt:
        summary_bits.append(f"Adresse: {listing.adresse_objekt}")
    if listing.ansprechpartner:
        summary_bits.append(f"Ansprechpartner: {listing.ansprechpartner}")
    if listing.recipient_email:
        summary_bits.append(f"E-Mail: {listing.recipient_email}")

    if summary_bits:
        await update.effective_message.reply_text("Erkannt:\n- " + "\n- ".join(summary_bits))
    else:
        await update.effective_message.reply_text(
            "Listing erhalten. Einige Angaben fehlen noch – ich frage sie jetzt der Reihe nach ab."
        )

    return await _ask_next_missing(update, context)


async def _scrape_into_listing(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    listing: ListingInfo,
    config: Config,
) -> None:
    """Fill missing listing fields by opening the URL in a browser."""
    message = update.effective_message
    status = await message.reply_text("Öffne das Inserat und lese die Daten aus…")

    result = await scrape_listing(
        listing.source_url,
        headless=config.scraper_headless,
    )

    if not result.ok:
        await status.edit_text(
            f"Automatisches Auslesen nicht möglich ({result.error}). "
            "Ich frage die Daten gleich manuell ab."
        )
        return

    listing.adresse_objekt = listing.adresse_objekt or result.adresse_objekt
    listing.ansprechpartner = listing.ansprechpartner or result.ansprechpartner
    listing.recipient_email = listing.recipient_email or result.recipient_email
    listing.listing_title = result.title
    listing.refresh_missing()

    await status.edit_text("Inserat ausgelesen:\n" + result.as_summary())


async def receive_address(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    listing = _get_listing(context)
    listing.adresse_objekt = (update.effective_message.text or "").strip()
    return await _ask_next_missing(update, context)


async def receive_contact(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    listing = _get_listing(context)
    listing.ansprechpartner = (update.effective_message.text or "").strip()
    return await _ask_next_missing(update, context)


async def receive_email(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    listing = _get_listing(context)
    value = (update.effective_message.text or "").strip()
    if not looks_like_email(value):
        await update.effective_message.reply_text(
            "Das sieht nicht nach einer gültigen E-Mail aus. Bitte erneut senden."
        )
        return WAITING_FOR_EMAIL
    listing.recipient_email = value

    # If we were collecting email just before send, try sending now.
    if context.user_data.get("pending_send"):
        context.user_data["pending_send"] = False
        return await _send_email_now(update, context)

    return await _ask_next_missing(update, context)


async def receive_einzugsdatum(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    listing = _get_listing(context)
    listing.einzugsdatum = (update.effective_message.text or "").strip()
    return await _ask_next_missing(update, context)


async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    data = query.data or ""

    if data == CALLBACK_CANCEL:
        return await cancel(update, context)

    if data == CALLBACK_EDIT:
        await query.edit_message_reply_markup(reply_markup=None)
        await query.message.reply_text(
            "Welches Feld möchtest du ändern?",
            reply_markup=_edit_field_keyboard(),
        )
        return WAITING_FOR_EDIT_FIELD

    if data == CALLBACK_SEND:
        return await _send_email_now(update, context)

    edit_map = {
        CALLBACK_EDIT_ADDRESS: "adresse_objekt",
        CALLBACK_EDIT_CONTACT: "ansprechpartner",
        CALLBACK_EDIT_EMAIL: "recipient_email",
        CALLBACK_EDIT_EINZUG: "einzugsdatum",
    }
    if data in edit_map:
        field = edit_map[data]
        context.user_data["edit_field"] = field
        await query.message.reply_text(
            f"Neuer Wert für <b>{FIELD_LABELS[field]}</b>:",
            parse_mode=ParseMode.HTML,
        )
        return WAITING_FOR_EDIT_VALUE

    await query.message.reply_text("Unbekannte Aktion.")
    return CONFIRMING


async def receive_edit_value(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    field = context.user_data.get("edit_field")
    value = (update.effective_message.text or "").strip()
    listing = _get_listing(context)

    if field == "recipient_email" and not looks_like_email(value):
        await update.effective_message.reply_text(
            "Ungültige E-Mail. Bitte erneut senden oder /cancel."
        )
        return WAITING_FOR_EDIT_VALUE

    if field and hasattr(listing, field):
        setattr(listing, field, value)

    context.user_data.pop("edit_field", None)
    await update.effective_message.reply_text("Aktualisiert.")
    return await _ask_next_missing(update, context)


async def _send_email_now(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    listing = _get_listing(context)
    config: Config = context.application.bot_data["config"]
    message = update.effective_message

    if not listing.adresse_objekt or not listing.ansprechpartner:
        await message.reply_text("Adresse und Ansprechpartner werden zum Senden benötigt.")
        return await _ask_next_missing(update, context)

    if not listing.einzugsdatum:
        listing.einzugsdatum = config.default_einzugsdatum

    if not listing.recipient_email:
        context.user_data["pending_send"] = True
        await message.reply_text(
            "Zum Senden fehlt noch die Empfänger-E-Mail. Bitte jetzt senden:"
        )
        return WAITING_FOR_EMAIL

    actual_recipient = resolve_recipient(config, listing.recipient_email)
    status_msg = await message.reply_text("Sende E-Mail…")
    try:
        await asyncio.to_thread(
            send_bewerbung_email,
            config,
            to_email=listing.recipient_email,
            adresse_objekt=listing.adresse_objekt,
            ansprechpartner=listing.ansprechpartner,
            einzugsdatum=listing.einzugsdatum,
        )
    except Exception as exc:
        logger.exception("Failed to send Bewerbung email")
        await status_msg.edit_text(f"E-Mail fehlgeschlagen: {exc}")
        await message.reply_text(
            "Du kannst es erneut versuchen:",
            reply_markup=_action_keyboard(),
        )
        return CONFIRMING

    note = ""
    if actual_recipient != listing.recipient_email:
        note = f" (TESTMODUS statt {listing.recipient_email})"
    await status_msg.edit_text(
        f"E-Mail erfolgreich an <code>{actual_recipient}</code> gesendet.{note}",
        parse_mode=ParseMode.HTML,
    )
    context.user_data.clear()
    await message.reply_text("Fertig. Sende /start für die nächste Bewerbung.")
    return ConversationHandler.END


def build_conversation_handler() -> ConversationHandler:
    return ConversationHandler(
        entry_points=[
            CommandHandler("start", start),
            MessageHandler(filters.TEXT & ~filters.COMMAND, receive_listing),
        ],
        states={
            WAITING_FOR_LISTING: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, receive_listing),
            ],
            WAITING_FOR_ADDRESS: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, receive_address),
            ],
            WAITING_FOR_CONTACT: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, receive_contact),
            ],
            WAITING_FOR_EMAIL: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, receive_email),
            ],
            WAITING_FOR_EINZUG: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, receive_einzugsdatum),
            ],
            WAITING_FOR_EDIT_FIELD: [
                CallbackQueryHandler(on_callback),
            ],
            WAITING_FOR_EDIT_VALUE: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, receive_edit_value),
            ],
            CONFIRMING: [
                CallbackQueryHandler(on_callback),
                MessageHandler(filters.TEXT & ~filters.COMMAND, receive_listing),
            ],
        },
        fallbacks=[
            CommandHandler("cancel", cancel),
            CallbackQueryHandler(on_callback, pattern=r"^bewerbung:cancel$"),
        ],
        allow_reentry=True,
        per_chat=True,
        per_user=True,
        per_message=False,
    )


def register_handlers(application: Application) -> None:
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(build_conversation_handler())
