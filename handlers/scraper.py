"""Scrape apartment listing pages for address, contact name and email."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass

from handlers.parser import EMAIL_RE, hostname_from_url

logger = logging.getLogger(__name__)

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36"
)

# IS24 serves a bot-check page to headless browsers, so scraping runs headed by default.
STEALTH_INIT_SCRIPT = "Object.defineProperty(navigator,'webdriver',{get:()=>undefined})"

IS24_KEYVALUES_RE = re.compile(r"keyValues\s*=\s*(\{.*?\});", re.S)
NO_INFO_VALUES = {"", "no_information", "none", "null", "keine angabe"}


@dataclass
class ScrapeResult:
    url: str
    ok: bool
    adresse_objekt: str | None = None
    ansprechpartner: str | None = None
    recipient_email: str | None = None
    title: str | None = None
    error: str | None = None

    def as_summary(self) -> str:
        if not self.ok:
            return f"Scrape fehlgeschlagen: {self.error}"
        bits = [
            f"Titel: {self.title or '—'}",
            f"Adresse: {self.adresse_objekt or '—'}",
            f"Ansprechpartner: {self.ansprechpartner or '—'}",
            f"E-Mail: {self.recipient_email or '—'}",
        ]
        return "\n".join(bits)


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    text = re.sub(r"\s+", " ", value).strip(" \t\n,;:|")
    if not text or text.lower() in NO_INFO_VALUES:
        return None
    return text


def _address_from_keyvalues(data: dict[str, str]) -> str | None:
    street = _clean(data.get("obj_street"))
    number = _clean(data.get("obj_houseNumber"))
    zip_code = _clean(data.get("obj_zipCode"))
    city = _clean(data.get("obj_regio2"))
    district = _clean(data.get("obj_regio4")) or _clean(data.get("obj_regio3"))

    street_part = " ".join(part for part in (street, number) if part)
    city_part = " ".join(part for part in (zip_code, city) if part)

    if street_part and city_part:
        return f"{street_part}, {city_part}"
    if street_part:
        return street_part
    if district and city_part:
        return f"{district}, {city_part}"
    return city_part or district


def _parse_is24_keyvalues(html: str) -> dict[str, str]:
    match = IS24_KEYVALUES_RE.search(html)
    if not match:
        return {}
    try:
        return json.loads(match.group(1))
    except json.JSONDecodeError:
        logger.debug("Could not decode IS24 keyValues blob")
        return {}


def _address_from_jsonld(html: str) -> str | None:
    for block in re.finditer(r'application/ld\+json"[^>]*>(.*?)</script>', html, re.S):
        try:
            data = json.loads(block.group(1))
        except json.JSONDecodeError:
            continue
        for node in _iter_jsonld_nodes(data):
            address = node.get("address")
            if isinstance(address, dict):
                street = _clean(address.get("streetAddress"))
                zip_code = _clean(address.get("postalCode"))
                city = _clean(address.get("addressLocality"))
                city_part = " ".join(part for part in (zip_code, city) if part)
                if street and city_part:
                    return f"{street}, {city_part}"
                if street or city_part:
                    return street or city_part
    return None


def _iter_jsonld_nodes(data: object):
    if isinstance(data, dict):
        if "@graph" in data and isinstance(data["@graph"], list):
            for item in data["@graph"]:
                yield from _iter_jsonld_nodes(item)
        yield data
    elif isinstance(data, list):
        for item in data:
            yield from _iter_jsonld_nodes(item)


async def _text_of(page, selector: str) -> str | None:
    locator = page.locator(selector).first
    try:
        if await locator.count() == 0:
            return None
        return _clean(await locator.inner_text())
    except Exception:
        return None


async def scrape_listing(
    url: str,
    *,
    headless: bool = False,
    timeout_ms: int = 45_000,
) -> ScrapeResult:
    """Open a listing in a real browser and pull out the fields we need."""
    try:
        from playwright.async_api import async_playwright
    except ImportError as exc:
        return ScrapeResult(url=url, ok=False, error=f"Playwright fehlt: {exc}")

    logger.info("Scraping listing %s (headless=%s)", url, headless)

    try:
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(
                headless=headless,
                args=["--disable-blink-features=AutomationControlled"],
            )
            try:
                context = await browser.new_context(
                    user_agent=USER_AGENT,
                    locale="de-DE",
                    timezone_id="Europe/Berlin",
                    viewport={"width": 1440, "height": 900},
                )
                await context.add_init_script(STEALTH_INIT_SCRIPT)
                page = await context.new_page()
                page.set_default_timeout(timeout_ms)
                await page.goto(url, wait_until="domcontentloaded")
                await page.wait_for_timeout(3000)

                title = _clean(await page.title())
                html = await page.content()

                if "Ich bin kein Roboter" in html:
                    return ScrapeResult(
                        url=url,
                        ok=False,
                        title=title,
                        error="Portal hat den Zugriff blockiert (Bot-Check).",
                    )

                result = ScrapeResult(url=url, ok=True, title=title)
                host = hostname_from_url(url) or ""

                if "immobilienscout24" in host:
                    await _fill_from_is24(page, html, result)
                else:
                    await _fill_generic(page, html, result)

                if not result.recipient_email:
                    result.recipient_email = await _find_email(page, html)

                return result
            finally:
                await browser.close()
    except Exception as exc:
        logger.exception("Scrape failed for %s", url)
        return ScrapeResult(url=url, ok=False, error=str(exc))


async def _fill_from_is24(page, html: str, result: ScrapeResult) -> None:
    key_values = _parse_is24_keyvalues(html)
    result.adresse_objekt = (
        _address_from_keyvalues(key_values)
        or await _text_of(page, '[data-qa="is24-expose-address"]')
        or _address_from_jsonld(html)
    )
    result.ansprechpartner = (
        await _text_of(page, '[data-qa="contactName"]')
        or await _text_of(page, ".is24qa-ansprechpartner")
    )
    if result.ansprechpartner:
        result.ansprechpartner = _strip_salutation(result.ansprechpartner)


async def _fill_generic(page, html: str, result: ScrapeResult) -> None:
    result.adresse_objekt = _address_from_jsonld(html) or await _text_of(
        page, '[class*="address"], [data-qa*="address"], [itemprop="address"]'
    )
    contact = await _text_of(
        page, '[class*="contact-name"], [data-qa*="contactName"], [itemprop="name"]'
    )
    result.ansprechpartner = _strip_salutation(contact) if contact else None


def _strip_salutation(name: str) -> str | None:
    cleaned = re.sub(
        r"^\s*(herr|frau|mr\.?|mrs\.?|ms\.?|dipl\.?-?\w*)\s+", "", name, flags=re.IGNORECASE
    )
    return _clean(cleaned) or _clean(name)


async def _find_email(page, html: str) -> str | None:
    mailto = re.search(r'mailto:([^"\'?\s>]+)', html)
    if mailto:
        return _clean(mailto.group(1))
    try:
        body = await page.inner_text("body")
    except Exception:
        return None
    match = EMAIL_RE.search(body or "")
    if not match:
        return None
    candidate = match.group(0)
    # Portal support addresses are not the landlord.
    if re.search(r"(support|info|noreply|no-reply|service)@", candidate, re.IGNORECASE):
        return None
    return candidate
