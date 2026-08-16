"""Extract apartment listing fields from free text or listing URLs."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urlparse

URL_RE = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)

# Common German street patterns, e.g. "Musterstraße 12", "Hauptstr. 5a, 80331 München"
ADDRESS_RE = re.compile(
    r"(?P<street>"
    r"[A-Za-zÄÖÜäöüß][\wÄÖÜäöüß.\-]*"
    r"(?:straße|strasse|str\.|weg|platz|allee|gasse|ring|ufer|bogen)"
    r")"
    r"[ \t]+(?P<number>\d+[a-zA-Z]?)"
    r"(?:[ \t]*[,/]?[ \t]*(?P<plz>\d{5})[ \t]+(?P<city>[A-Za-zÄÖÜäöüß][\wÄÖÜäöüß\-]*(?:[ \t]+[A-Za-zÄÖÜäöüß][\wÄÖÜäöüß\-]*)?))?",
    re.IGNORECASE,
)

CONTACT_PATTERNS = [
    re.compile(
        r"(?:ansprechpartner(?:in)?|vermieter(?:in)?|makler(?:in)?)\s*[:\-]?\s*"
        r"(?:herr|frau|mr\.?|mrs\.?|ms\.?)?[ \t]*"
        r"(?P<name>[A-Za-zÄÖÜäöüß][\wÄÖÜäöüß\-]+(?:[ \t]+[A-Za-zÄÖÜäöüß][\wÄÖÜäöüß\-]+)?)",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?P<label>Herr|Frau)[ \t]+(?P<name>[A-Za-zÄÖÜäöüß][\wÄÖÜäöüß\-]+(?:[ \t]+[A-Za-zÄÖÜäöüß][\wÄÖÜäöüß\-]+)?)\b"
    ),
]

EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")

EINZUG_RE = re.compile(
    r"(?:einzug|verfügbar|frei)\s*(?:ab|from)?\s*[:\-]?\s*"
    r"(?P<date>\d{1,2}[./]\d{1,2}[./]\d{2,4}|sofort|nächstmöglich|ab sofort)",
    re.IGNORECASE,
)


@dataclass
class ListingInfo:
    """Structured fields needed to render and send a Bewerbung."""

    adresse_objekt: str | None = None
    ansprechpartner: str | None = None
    recipient_email: str | None = None
    einzugsdatum: str | None = None
    source_url: str | None = None
    listing_title: str | None = None
    raw_text: str = ""
    missing_fields: list[str] = field(default_factory=list)

    def refresh_missing(self) -> list[str]:
        missing: list[str] = []
        if not self.adresse_objekt:
            missing.append("adresse_objekt")
        if not self.ansprechpartner:
            missing.append("ansprechpartner")
        if not self.recipient_email:
            missing.append("recipient_email")
        if not self.einzugsdatum:
            missing.append("einzugsdatum")
        self.missing_fields = missing
        return missing

    def is_complete_for_preview(self) -> bool:
        """Address + contact are enough to preview the letter."""
        return bool(self.adresse_objekt and self.ansprechpartner)

    def is_complete_for_email(self) -> bool:
        return bool(
            self.adresse_objekt
            and self.ansprechpartner
            and self.recipient_email
            and self.einzugsdatum
        )


def extract_urls(text: str) -> list[str]:
    return URL_RE.findall(text or "")


def _format_address(match: re.Match[str]) -> str:
    street = match.group("street").strip()
    number = match.group("number").strip()
    plz = match.groupdict().get("plz")
    city = match.groupdict().get("city")
    if plz and city:
        city = city.strip(" .,;:")
        return f"{street} {number}, {plz} {city}"
    return f"{street} {number}"


def parse_listing_text(text: str, default_einzugsdatum: str | None = None) -> ListingInfo:
    """Parse free-form listing text or a pasted URL into ListingInfo."""
    cleaned = (text or "").strip()
    info = ListingInfo(raw_text=cleaned)

    urls = extract_urls(cleaned)
    if urls:
        info.source_url = urls[0]

    address_match = ADDRESS_RE.search(cleaned)
    if address_match:
        info.adresse_objekt = _format_address(address_match)

    for pattern in CONTACT_PATTERNS:
        contact_match = pattern.search(cleaned)
        if contact_match:
            name = contact_match.group("name").strip()
            # Skip obvious non-names
            if name.lower() not in {"adresse", "email", "telefon", "kontakt"}:
                info.ansprechpartner = name
                break

    email_match = EMAIL_RE.search(cleaned)
    if email_match:
        info.recipient_email = email_match.group(0)

    einzugs_match = EINZUG_RE.search(cleaned)
    if einzugs_match:
        info.einzugsdatum = einzugs_match.group("date").strip()
    elif default_einzugsdatum:
        info.einzugsdatum = default_einzugsdatum

    # If the message is only a URL, leave fields empty for interactive prompts.
    if info.source_url and cleaned == info.source_url:
        info.refresh_missing()
        return info

    info.refresh_missing()
    return info


def is_probably_url_only(text: str) -> bool:
    cleaned = (text or "").strip()
    urls = extract_urls(cleaned)
    if not urls:
        return False
    remainder = URL_RE.sub("", cleaned).strip()
    return not remainder


def looks_like_email(text: str) -> bool:
    return bool(EMAIL_RE.fullmatch((text or "").strip()))


def hostname_from_url(url: str | None) -> str | None:
    if not url:
        return None
    try:
        host = urlparse(url).hostname
        return host
    except Exception:
        return None
