# House Bewerbung Bot

Telegram bot that reads an apartment listing, drafts the German application letter
(Bewerbungsschreiben) and emails it with your Bewerbungsmappe PDF attached.

## Setup

```bash
uv sync
uv run playwright install chromium
uv run python scripts/generate_placeholder_pdf.py
cp .env.example .env   # then fill in token / SMTP credentials
```

## Run

```bash
uv run main.py
```

## Usage

Paste a listing URL into the chat. The bot opens the page in a browser, pulls out the
address and contact name, and only asks you for whatever it could not find. Then it shows
a preview with **Gửi Email** | **Chỉnh sửa** | **Hủy**.

## Test mode

While `TEST_MODE=true`, every email is redirected to `TEST_RECIPIENT` instead of the
landlord, the subject is prefixed with `[TEST]`, and the body notes the intended recipient.
Set `TEST_MODE=false` when you are ready to apply for real.

You can also check a single listing from the command line:

```bash
uv run python scripts/test_bewerbung.py <listing-url>          # dry run, prints the letter
uv run python scripts/test_bewerbung.py <listing-url> --send   # actually sends
```

## Notes

- Portals such as ImmobilienScout24 block headless browsers, so `SCRAPER_HEADLESS=false`
  is the default and a browser window opens briefly during scraping.
- IS24 hides landlord email addresses behind their own contact form, so for those listings
  the bot cannot find an address to email; supply one, or use the Playwright flow in
  `handlers/web_handler.py` to fill the portal form.
- Replace `attachments/Bewerbungsmappe_Le_Do.pdf` with your real application PDF.
