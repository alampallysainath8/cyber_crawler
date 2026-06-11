"""MCP-based crawler: BFS navigation + content extraction via @playwright/mcp.

How it differs from the Python Playwright crawler
--------------------------------------------------
- Page HTML is retrieved via ``browser_evaluate`` (JS injection) instead of
  Playwright's native ``page.content()``.
- Links are extracted from the **accessibility snapshot** (regex on the
  ``[text](url)`` format that ``browser_snapshot`` emits) *and* via JS eval
  as a fallback.
- There is only one logical "page" in the MCP browser at a time; the crawler
  navigates sequentially (BFS) rather than opening parallel pages.
- Retry and delay logic is identical to the original Navigator.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Awaitable, Callable, Set
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from app.mcp.browser_client import MCPBrowserClient
from app.utils.config import Config
from app.utils.helpers import (
    is_allowed_domain,
    is_binary_url,
    is_valid_url,
    random_delay,
    sanitize_text,
    truncate,
)
from app.utils.logger import logger

MCPPageCallback = Callable[["MCPPageContent", str], Awaitable[None]]


@dataclass
class MCPPageContent:
    """Structured content extracted from one page via the MCP browser."""

    url: str
    title: str
    text: str                               # full visible text (from HTML via BS4)
    snapshot: str                           # raw accessibility snapshot text
    paragraphs: list[str] = field(default_factory=list)
    links: list[str] = field(default_factory=list)
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


class MCPCrawler:
    """BFS page crawler powered by :class:`~app.mcp.browser_client.MCPBrowserClient`.

    Attributes
    ----------
    visited:
        Set of URLs visited in the current run.
    queue:
        Ordered list of URLs still to visit.
    """

    def __init__(self, browser: MCPBrowserClient, config: Config) -> None:
        self._browser = browser
        self._config = config
        self.visited: Set[str] = set()
        self.queue: list[str] = []

    # ── Navigation with retry ─────────────────────────────────────────────────

    async def _navigate(self, url: str) -> bool:
        """Navigate to *url* with exponential-backoff retry."""
        cfg = self._config
        for attempt in range(1, cfg.max_retries + 1):
            try:
                ok = await self._browser.navigate(url)
                if ok:
                    return True
            except Exception as exc:
                logger.warning(
                    "mcp_navigate_retry",
                    url=url, attempt=attempt, error=str(exc),
                )
            if attempt < cfg.max_retries:
                await asyncio.sleep(2 ** attempt)
        logger.error("mcp_navigate_exhausted", url=url)
        return False

    # ── Content extraction ────────────────────────────────────────────────────

    async def extract(self, url: str) -> MCPPageContent | None:
        """Extract structured content from the currently loaded page.

        Strategy
        --------
        1. Retrieve raw HTML via ``browser_evaluate`` → parse with BeautifulSoup.
        2. Retrieve accessibility snapshot for a clean text fallback.
        3. Extract links from the snapshot (regex) and from JS eval.
        """
        try:
            # ── HTML via JS eval ──────────────────────────────────────────────
            html = await self._browser.get_html()
            soup = BeautifulSoup(html, "lxml")

            # Strip noise tags
            for tag in soup(["script", "style", "nav", "footer", "header", "aside"]):
                tag.decompose()

            title = sanitize_text(soup.find("title").get_text()) if soup.find("title") else ""
            text = sanitize_text(soup.get_text(separator=" "))
            paragraphs = [
                sanitize_text(p.get_text())
                for p in soup.find_all("p")
                if p.get_text(strip=True)
            ]

            # ── Links ─────────────────────────────────────────────────────────
            # Prefer snapshot links (simpler); fall back to JS hrefs
            snap_links = await self._browser.get_links()
            if not snap_links:
                raw_js = await self._browser.evaluate(
                    "JSON.stringify("
                    "  Array.from(document.querySelectorAll('a[href]'))"
                    "  .map(a => a.href)"
                    "  .filter(h => h.startsWith('http'))"
                    ")"
                )
                import json
                try:
                    snap_links = json.loads(raw_js) if raw_js else []
                except Exception:
                    snap_links = []

            # ── Accessibility snapshot (for text fallback / debugging) ─────────
            snapshot = await self._browser.snapshot()

            logger.info(
                "mcp_extraction_success",
                url=url,
                text_chars=len(text),
                links=len(snap_links),
            )
            return MCPPageContent(
                url=url,
                title=title,
                text=text,
                snapshot=snapshot,
                paragraphs=paragraphs,
                links=snap_links,
            )

        except Exception as exc:
            logger.error("mcp_extraction_failed", url=url, error=str(exc))
            # Save a screenshot for post-crawl debugging
            png = await self._browser.screenshot()
            if png:
                shot_path = self._config.screenshots_dir / f"mcp_failed_{hash(url) & 0xFFFF:04x}.png"
                self._config.screenshots_dir.mkdir(parents=True, exist_ok=True)
                shot_path.write_bytes(png)
                logger.warning("mcp_screenshot_saved", path=str(shot_path))
            return None

    # ── Link filtering ────────────────────────────────────────────────────────

    def _filter_links(self, links: list[str]) -> list[str]:
        """Keep only valid, unvisited, domain-allowed, non-binary links."""
        cfg = self._config
        out: list[str] = []
        for url in links:
            url = url.split("#")[0]  # strip fragment
            if (
                is_valid_url(url)
                and is_allowed_domain(url, cfg.allowed_domains)
                and not is_binary_url(url)
                and url not in self.visited
                and url not in self.queue
            ):
                out.append(url)
        return list(dict.fromkeys(out))

    # ── BFS crawl loop ────────────────────────────────────────────────────────

    async def crawl(
        self,
        start_urls: list[str],
        on_page_callback: MCPPageCallback,
    ) -> None:
        """BFS crawl starting from *start_urls*.

        For each successfully loaded page, calls
        ``on_page_callback(content, url)`` with the extracted
        :class:`MCPPageContent`.  Skips pages where extraction fails.

        Stops when the queue is empty or ``MAX_PAGES`` have been visited.
        """
        cfg = self._config
        self.queue = list(start_urls)

        while self.queue and len(self.visited) < cfg.max_pages:
            url = self.queue.pop(0)
            if url in self.visited:
                continue
            self.visited.add(url)

            success = await self._navigate(url)
            if not success:
                continue

            content = await self.extract(url)
            if content is None:
                continue

            await on_page_callback(content, url)

            new_links = self._filter_links(content.links)
            self.queue.extend(new_links)

            logger.info(
                "mcp_crawl_progress",
                visited=len(self.visited),
                queued=len(self.queue),
                max_pages=cfg.max_pages,
            )

            await random_delay(cfg.min_delay, cfg.max_delay)
