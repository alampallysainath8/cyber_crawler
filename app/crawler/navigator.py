"""BFS page navigator with retry logic and domain-restricted link extraction."""
from __future__ import annotations

import asyncio
from typing import Awaitable, Callable, Set
from urllib.parse import urljoin

from playwright.async_api import BrowserContext, Page

from app.utils.config import Config
from app.utils.helpers import (
    is_allowed_domain,
    is_binary_url,
    is_valid_url,
    random_delay,
)
from app.utils.logger import logger

# Type alias for the per-page callback
PageCallback = Callable[[Page, str], Awaitable[None]]


class Navigator:
    """Breadth-first crawler that stays within the configured allowed domains.

    Attributes
    ----------
    visited:
        Set of URLs already fetched in this session.
    queue:
        Ordered list of URLs waiting to be fetched.
    """

    def __init__(self, context: BrowserContext, config: Config) -> None:
        self._context = context
        self._config = config
        self.visited: Set[str] = set()
        self.queue: list[str] = []

    # ── Navigation ────────────────────────────────────────────────────────────

    async def navigate(self, url: str, page: Page) -> bool:
        """Navigate *page* to *url* with exponential-backoff retry.

        Returns:
            ``True`` on success, ``False`` after all retries are exhausted.
        """
        cfg = self._config
        for attempt in range(1, cfg.max_retries + 1):
            try:
                await page.goto(
                    url,
                    wait_until="load",
                    timeout=cfg.crawl_timeout,
                )
                logger.info("page_visited", url=url, attempt=attempt)
                return True
            except Exception as exc:
                logger.warning(
                    "navigate_retry",
                    url=url,
                    attempt=attempt,
                    max_retries=cfg.max_retries,
                    error=str(exc),
                )
                if attempt < cfg.max_retries:
                    await asyncio.sleep(2 ** attempt)  # 2 s, 4 s, 8 s …

        logger.error("navigate_failed", url=url)
        return False

    # ── Link extraction ───────────────────────────────────────────────────────

    async def extract_links(self, page: Page) -> list[str]:
        """Return valid, unvisited, domain-allowed links found on *page*.

        Filters applied:
        - Absolute http/https URLs only (relative hrefs are resolved first).
        - Must belong to an allowed domain.
        - Must not point to binary/downloadable files.
        - Must not already be in ``visited``.
        """
        cfg = self._config
        base_url = page.url

        raw: list[str] = await page.eval_on_selector_all(
            "a[href]", "els => els.map(e => e.getAttribute('href'))"
        )

        links: list[str] = []
        for href in raw:
            if not href:
                continue
            if href.startswith(("#", "javascript:", "mailto:", "tel:")):
                continue
            absolute = urljoin(base_url, href).split("#")[0]  # strip fragment
            if (
                is_valid_url(absolute)
                and is_allowed_domain(absolute, cfg.allowed_domains)
                and not is_binary_url(absolute)
                and absolute not in self.visited
            ):
                links.append(absolute)

        unique = list(dict.fromkeys(links))  # deduplicate, preserve order
        logger.debug("links_extracted", url=base_url, count=len(unique))
        return unique

    # ── Crawl loop ────────────────────────────────────────────────────────────

    async def crawl(
        self,
        start_urls: list[str],
        on_page_callback: PageCallback,
    ) -> None:
        """BFS crawl starting from *start_urls*.

        For each successfully loaded page the coroutine calls
        ``on_page_callback(page, url)`` so callers can perform extraction
        without coupling to the navigation logic.

        The crawl stops when either the queue is empty or ``MAX_PAGES`` have
        been visited.  A randomised inter-request delay is applied between
        pages to avoid overloading the server.
        """
        cfg = self._config
        self.queue = list(start_urls)
        page: Page = await self._context.new_page()

        try:
            while self.queue and len(self.visited) < cfg.max_pages:
                url = self.queue.pop(0)
                if url in self.visited:
                    continue

                self.visited.add(url)
                success = await self.navigate(url, page)
                if not success:
                    continue

                # Delegate content work to the caller
                await on_page_callback(page, url)

                # Discover new links and enqueue
                try:
                    new_links = await self.extract_links(page)
                except Exception as exc:
                    # Browser or page was closed externally — exit cleanly
                    logger.warning("extract_links_failed", url=url, error=str(exc))
                    break
                for link in new_links:
                    if link not in self.visited and link not in self.queue:
                        self.queue.append(link)

                logger.info(
                    "crawl_progress",
                    visited=len(self.visited),
                    queued=len(self.queue),
                    max_pages=cfg.max_pages,
                )

                await random_delay(cfg.min_delay, cfg.max_delay)
        except Exception as exc:
            logger.warning("crawl_interrupted", error=str(exc))
        finally:
            try:
                await page.close()
            except Exception:
                pass
