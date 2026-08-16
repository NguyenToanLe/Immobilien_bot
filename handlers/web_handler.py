"""Playwright scaffold for portal-based Bewerbung submission."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class WebSubmissionResult:
    success: bool
    url: str
    message: str
    details: dict[str, Any] | None = None


class WebAutomationHandler:
    """
    Basic browser-automation scaffold for platforms without a public email.

    Concrete site flows (ImmobilienScout24, Immowelt, etc.) can be added later
    as dedicated methods. This class only provides a reusable Playwright shell.
    """

    def __init__(self, headless: bool = True, timeout_ms: int = 30_000) -> None:
        self.headless = headless
        self.timeout_ms = timeout_ms

    async def open_listing(self, url: str) -> WebSubmissionResult:
        """Open a listing URL and return basic page metadata."""
        try:
            from playwright.async_api import async_playwright
        except ImportError as exc:
            raise RuntimeError(
                "Playwright is not installed. Run: uv add playwright && "
                "uv run playwright install chromium"
            ) from exc

        logger.info("Opening listing with Playwright: %s", url)

        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(headless=self.headless)
            try:
                page = await browser.new_page()
                page.set_default_timeout(self.timeout_ms)
                response = await page.goto(url, wait_until="domcontentloaded")
                title = await page.title()
                status = response.status if response else None
                return WebSubmissionResult(
                    success=bool(response and response.ok),
                    url=url,
                    message=f"Opened listing (HTTP {status}): {title}",
                    details={"title": title, "status": status},
                )
            finally:
                await browser.close()

    async def submit_application(
        self,
        url: str,
        *,
        cover_letter: str,
        contact_name: str | None = None,
    ) -> WebSubmissionResult:
        """
        Placeholder for platform-specific form submission.

        Override or extend this method per portal. The default implementation
        only opens the page and does not submit anything.
        """
        result = await self.open_listing(url)
        logger.warning(
            "submit_application is a scaffold only; no form was filled for %s "
            "(contact=%s, letter_len=%d)",
            url,
            contact_name,
            len(cover_letter or ""),
        )
        return WebSubmissionResult(
            success=False,
            url=url,
            message=(
                "Web automation scaffold only: listing was opened, but no "
                "portal-specific submit flow is implemented yet."
            ),
            details={
                **(result.details or {}),
                "scaffold": True,
                "contact_name": contact_name,
            },
        )
