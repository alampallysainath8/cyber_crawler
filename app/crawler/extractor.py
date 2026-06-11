"""Page content extraction using BeautifulSoup."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from playwright.async_api import Page

from app.utils.helpers import sanitize_text
from app.utils.logger import logger


@dataclass
class PageContent:
    """All structured data extracted from a single page."""

    url: str
    title: str
    text: str
    paragraphs: list[str] = field(default_factory=list)
    tables: list[list[list[str]]] = field(default_factory=list)
    links: list[dict[str, str]] = field(default_factory=list)
    metadata: dict[str, str] = field(default_factory=dict)
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


class ContentExtractor:
    """Extracts structured content from a live Playwright page.

    Retrieves the rendered HTML from Playwright, then delegates all
    parsing to BeautifulSoup so the logic stays testable and independent
    of the browser instance.
    """

    async def extract(self, page: Page) -> Optional[PageContent]:
        """Extract content from the page currently loaded in *page*.

        Waits for JavaScript-rendered content (SPAs) before parsing.
        Retries page.content() if a mid-navigation race condition is detected.

        Returns:
            A ``PageContent`` object on success, or ``None`` if parsing fails.
        """
        import asyncio
        url = page.url
        try:
            # Wait for the initial load event
            await page.wait_for_load_state("load", timeout=20000)
            # Try networkidle — SPAs (skool.com) rarely reach it, ignore timeout
            try:
                await page.wait_for_load_state("networkidle", timeout=8000)
            except Exception:
                pass

            # Retry page.content() — skool.com fires a JS redirect after load,
            # causing "page is navigating" errors if we read content too quickly.
            html: str = ""
            for attempt in range(4):
                try:
                    html = await page.content()
                    break
                except Exception as content_exc:
                    if "navigating" not in str(content_exc).lower() or attempt == 3:
                        raise
                    wait = 1.5 * (attempt + 1)   # 1.5 s, 3 s, 4.5 s
                    logger.debug(
                        "content_retry",
                        attempt=attempt + 1,
                        wait_s=wait,
                        url=url,
                    )
                    await asyncio.sleep(wait)
                    # Re-wait for page to settle after the redirect
                    try:
                        await page.wait_for_load_state("load", timeout=15000)
                        await page.wait_for_load_state("networkidle", timeout=5000)
                    except Exception:
                        pass

            soup = BeautifulSoup(html, "lxml")

            content = PageContent(
                url=url,
                title=self._extract_title(soup),
                text=self._extract_text(soup),
                paragraphs=self._extract_paragraphs(soup),
                tables=self._extract_tables(soup),
                links=self._extract_links(soup, url),
                metadata=self._extract_metadata(soup),
            )
            logger.info(
                "extraction_success",
                url=url,
                text_chars=len(content.text),
                paragraphs=len(content.paragraphs),
            )
            return content
        except Exception as exc:
            logger.error("extraction_failed", url=url, error=str(exc))
            return None

    # ── Private helpers ───────────────────────────────────────────────────────

    def _extract_title(self, soup: BeautifulSoup) -> str:
        tag = soup.find("title")
        return sanitize_text(tag.get_text()) if tag else ""

    def _extract_text(self, soup: BeautifulSoup) -> str:
        """Return visible body text after stripping chrome/noise tags."""
        for tag in soup(["script", "style", "nav", "footer", "header", "aside"]):
            tag.decompose()
        return sanitize_text(soup.get_text(separator=" "))

    def _extract_paragraphs(self, soup: BeautifulSoup) -> list[str]:
        return [
            sanitize_text(p.get_text())
            for p in soup.find_all("p")
            if p.get_text(strip=True)
        ]

    def _extract_tables(self, soup: BeautifulSoup) -> list[list[list[str]]]:
        tables: list[list[list[str]]] = []
        for table in soup.find_all("table"):
            rows: list[list[str]] = []
            for tr in table.find_all("tr"):
                cells = [
                    sanitize_text(cell.get_text())
                    for cell in tr.find_all(["td", "th"])
                ]
                if cells:
                    rows.append(cells)
            if rows:
                tables.append(rows)
        return tables

    def _extract_links(
        self, soup: BeautifulSoup, base_url: str
    ) -> list[dict[str, str]]:
        links: list[dict[str, str]] = []
        for a in soup.find_all("a", href=True):
            href: str = a["href"]
            if href.startswith(("#", "javascript:", "mailto:", "tel:")):
                continue
            links.append(
                {
                    "text": sanitize_text(a.get_text()),
                    "href": urljoin(base_url, href),
                }
            )
        return links

    def _extract_metadata(self, soup: BeautifulSoup) -> dict[str, str]:
        meta: dict[str, str] = {}
        for tag in soup.find_all("meta"):
            name = tag.get("name") or tag.get("property", "")
            content = tag.get("content", "")
            if name and content:
                meta[name.lower()] = content
        return meta
