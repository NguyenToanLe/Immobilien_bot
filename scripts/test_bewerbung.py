"""End-to-end check: scrape a listing, render the letter, optionally send it.

Usage:
    uv run python scripts/test_bewerbung.py <listing-url>          # dry run
    uv run python scripts/test_bewerbung.py <listing-url> --send   # really send
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import load_config  # noqa: E402
from handlers.email_handler import resolve_recipient, send_bewerbung_email  # noqa: E402
from handlers.parser import parse_listing_text  # noqa: E402
from handlers.scraper import scrape_listing  # noqa: E402
from handlers.template_handler import render_cover_letter, split_subject_and_body  # noqa: E402


async def main() -> None:
    if len(sys.argv) < 2:
        print(__doc__)
        raise SystemExit(2)

    url = sys.argv[1]
    do_send = "--send" in sys.argv
    config = load_config()

    listing = parse_listing_text(url, default_einzugsdatum=config.default_einzugsdatum)
    result = await scrape_listing(url, headless=config.scraper_headless)

    print("=== SCRAPE ===")
    print(result.as_summary())

    if result.ok:
        listing.adresse_objekt = listing.adresse_objekt or result.adresse_objekt
        listing.ansprechpartner = listing.ansprechpartner or result.ansprechpartner
        listing.recipient_email = listing.recipient_email or result.recipient_email

    if config.test_mode and config.test_recipient and not listing.recipient_email:
        listing.recipient_email = config.test_recipient

    if not listing.adresse_objekt or not listing.ansprechpartner:
        print("\nMissing required fields, cannot render:", listing.refresh_missing())
        raise SystemExit(1)

    letter = render_cover_letter(
        adresse_objekt=listing.adresse_objekt,
        ansprechpartner=listing.ansprechpartner,
        einzugsdatum=listing.einzugsdatum or config.default_einzugsdatum,
    )
    subject, body = split_subject_and_body(letter)

    print("\n=== EMAIL ===")
    print("intended :", listing.recipient_email)
    print("actual   :", resolve_recipient(config, listing.recipient_email))
    print("test_mode:", config.test_mode)
    print("subject  :", subject)
    print("\n" + body)

    if not do_send:
        print("\n[dry run] pass --send to actually deliver this email")
        return

    send_bewerbung_email(
        config,
        to_email=listing.recipient_email,
        adresse_objekt=listing.adresse_objekt,
        ansprechpartner=listing.ansprechpartner,
        einzugsdatum=listing.einzugsdatum or config.default_einzugsdatum,
    )
    print("\nSENT")


asyncio.run(main())
