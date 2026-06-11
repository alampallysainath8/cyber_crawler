"""Agentic keyword search: search-box interaction, pagination, screenshots.

Flow per keyword
----------------
1. Navigate to the site's search URL (falls back to TARGET_URL).
2. Locate the search input using the configured CSS selector.
3. Fill the keyword, then submit (press Enter or click the submit button).
4. Take a screenshot of the results page.
5. Invoke ``on_page_callback(page, url)`` so the caller can extract content.
6. Follow "next page" links until no more pages or MAX_SEARCH_PAGES reached.
7. Screenshot every subsequent page before extracting content.

Screenshot naming convention
-----------------------------
``screenshots/search_<keyword>_p<N>.png``   — search results page N
``screenshots/search_<keyword>_error.png``  — on any failure
``screenshots/login_success.png``           — called externally by main.py
"""
from __future__ import annotations

import asyncio
import re
from pathlib import Path
from typing import Awaitable, Callable
from urllib.parse import urljoin

from playwright.async_api import BrowserContext, Page

from app.utils.config import Config
from app.utils.helpers import random_delay
from app.utils.logger import logger

# Type alias for the per-page callback shared with Navigator
PageCallback = Callable[[Page, str], Awaitable[None]]

# Fallback next-page selectors tried in order when NEXT_PAGE_SELECTOR is unset
_NEXT_PAGE_FALLBACKS: list[str] = [
    'a[rel="next"]',
    'a:has-text("Next")',
    'a:has-text("next")',
    'a:has-text("›")',
    'a:has-text("»")',
    ".pagination .next a",
    ".next-page a",
    "li.next a",
    '[aria-label="Next page"]',
    '[aria-label="next page"]',
]


class SearchAgent:
    """Searches the target site for Renault keywords and paginates results.

    The agent deliberately does NOT bypass CAPTCHAs; it relies on the session
    saved during the manual login step.  All meaningful actions are
    photographed so an operator can audit what the agent observed.
    """

    def __init__(self, context: BrowserContext, config: Config) -> None:
        self._context = context
        self._config = config
        self._screenshots_dir: Path = config.screenshots_dir
        self._screenshots_dir.mkdir(parents=True, exist_ok=True)

    # ── Screenshot helper ─────────────────────────────────────────────────────

    async def screenshot(self, page: Page, label: str) -> None:
        """Capture a full-page screenshot and log its location.

        Uses a filesystem-safe filename derived from *label*.
        """
        safe = re.sub(r'[\\/:*?"<>| ]', "_", label)[:80]
        path = self._screenshots_dir / f"{safe}.png"
        try:
            await page.screenshot(path=str(path), full_page=True)
            logger.info("screenshot_taken", label=label, path=str(path))
        except Exception as exc:
            logger.warning("screenshot_failed", label=label, error=str(exc))

    # ── Core search logic ─────────────────────────────────────────────────────

    async def search_keyword(
        self,
        page: Page,
        keyword: str,
        on_page_callback: PageCallback,
    ) -> int:
        """Search for *keyword*, paginate through all results pages.

        Calls ``on_page_callback(page, url)`` on every results page so the
        caller's extractor/parser pipeline runs without coupling to this class.

        Returns:
            Number of result pages successfully processed.
        """
        cfg = self._config
        pages_processed = 0

        try:
            # ── Navigate to search entry-point ────────────────────────────────
            search_url = cfg.search_url or cfg.target_url
            logger.info("search_start", keyword=keyword, url=search_url)
            await page.goto(
                search_url,
                wait_until="domcontentloaded",
                timeout=cfg.crawl_timeout,
            )
            await random_delay(cfg.min_delay, cfg.max_delay)

            # ── Fill the search box ───────────────────────────────────────────
            selector = cfg.search_selector
            if not selector:
                logger.warning("search_selector_not_configured", keyword=keyword)
                return 0

            try:
                await page.wait_for_selector(selector, timeout=10_000)
            except Exception:
                logger.warning(
                    "search_box_not_found",
                    keyword=keyword,
                    selector=selector,
                )
                await self.screenshot(page, f"search_{keyword}_no_box")
                return 0

            await page.fill(selector, "")
            await page.fill(selector, keyword)
            logger.info("search_box_filled", keyword=keyword)

            # ── Fill advanced search-form fields ──────────────────────────────
            for field in cfg.search_form:
                fsel = field["selector"]
                ftype = field["type"]
                fval = field["value"]

                if not fsel or fval == "":
                    # Empty value means skip — don't change the field's default
                    continue

                try:
                    await page.wait_for_selector(fsel, timeout=5_000)
                except Exception:
                    logger.warning(
                        "search_form_field_not_found",
                        selector=fsel,
                        field_type=ftype,
                    )
                    continue

                try:
                    if ftype == "fill":
                        await page.fill(fsel, fval)
                        logger.debug("search_form_fill", selector=fsel, value=fval)

                    elif ftype == "check":
                        desired = fval.lower() == "true"
                        checked = await page.is_checked(fsel)
                        if checked != desired:
                            await page.click(fsel)
                        logger.debug("search_form_check", selector=fsel, checked=desired)

                    elif ftype == "select":
                        await page.select_option(fsel, value=fval)
                        logger.debug("search_form_select", selector=fsel, value=fval)

                except Exception as exc:
                    logger.warning(
                        "search_form_field_error",
                        selector=fsel,
                        field_type=ftype,
                        error=str(exc),
                    )

            await self.screenshot(page, f"search_{keyword}_filled")

            # ── Submit ────────────────────────────────────────────────────────
            if cfg.search_submit_selector:
                await page.click(cfg.search_submit_selector)
            else:
                await page.press(selector, "Enter")

            await page.wait_for_load_state("domcontentloaded", timeout=cfg.crawl_timeout)
            await random_delay(cfg.min_delay, cfg.max_delay)
            await self.screenshot(page, f"search_{keyword}_p1")

            # ── Process first page ────────────────────────────────────────────
            await on_page_callback(page, page.url)
            pages_processed += 1
            logger.info(
                "search_page_processed",
                keyword=keyword,
                page_num=pages_processed,
                url=page.url,
            )

            # ── Paginate ──────────────────────────────────────────────────────
            while pages_processed < cfg.max_search_pages:
                next_url = await self._find_next_page(page)
                if not next_url:
                    logger.info(
                        "search_pagination_exhausted",
                        keyword=keyword,
                        total_pages=pages_processed,
                    )
                    break

                logger.info(
                    "search_next_page",
                    keyword=keyword,
                    page_num=pages_processed + 1,
                    url=next_url,
                )
                await page.goto(
                    next_url,
                    wait_until="domcontentloaded",
                    timeout=cfg.crawl_timeout,
                )
                await random_delay(cfg.min_delay, cfg.max_delay)
                await self.screenshot(
                    page, f"search_{keyword}_p{pages_processed + 1}"
                )

                await on_page_callback(page, page.url)
                pages_processed += 1

        except Exception as exc:
            logger.error("search_keyword_failed", keyword=keyword, error=str(exc))
            try:
                await self.screenshot(page, f"search_{keyword}_error")
            except Exception:
                pass

        return pages_processed

    # ── Pagination detection ──────────────────────────────────────────────────

    async def _find_next_page(self, page: Page) -> str | None:
        """Detect and return the absolute URL of the next results page.

        Strategy (in order):
        1. Configured ``NEXT_PAGE_SELECTOR`` from .env.
        2. Walk a list of common pagination patterns.
        3. Return ``None`` when no next page is found.
        """
        cfg = self._config
        base_url = page.url

        selectors_to_try: list[str] = []
        if cfg.next_page_selector:
            selectors_to_try.append(cfg.next_page_selector)
        selectors_to_try.extend(_NEXT_PAGE_FALLBACKS)

        for sel in selectors_to_try:
            try:
                el = await page.query_selector(sel)
                if el is None:
                    continue

                # Skip visually disabled elements
                disabled = await el.get_attribute("disabled")
                aria_disabled = await el.get_attribute("aria-disabled")
                if disabled is not None or aria_disabled == "true":
                    continue

                href = await el.get_attribute("href")
                if href and not href.startswith("#"):
                    absolute = urljoin(base_url, href)
                    if absolute != base_url:
                        return absolute

                # Button / span without href — click and see if URL changes
                prev_url = page.url
                await el.click()
                await page.wait_for_load_state(
                    "domcontentloaded", timeout=cfg.crawl_timeout
                )
                await asyncio.sleep(0.5)
                if page.url != prev_url:
                    return page.url

            except Exception:
                continue

        return None

    # ── Public entry-point ────────────────────────────────────────────────────

    async def run_all_searches(
        self,
        on_page_callback: PageCallback,
        keywords: list[str] | None = None,
    ) -> dict[str, int]:
        """Search for every keyword and return a ``{keyword: pages_processed}`` map.

        Uses the keyword list from ``config.search_keywords`` by default,
        overridable via *keywords* parameter.

        A dedicated browser page is opened for the search session and closed
        on completion so it does not interfere with the BFS crawl phase.
        """
        cfg = self._config
        kw_list = keywords if keywords is not None else cfg.search_keywords
        results: dict[str, int] = {}

        page = await self._context.new_page()
        try:
            for kw in kw_list:
                count = await self.search_keyword(page, kw, on_page_callback)
                results[kw] = count
                logger.info(
                    "search_keyword_done",
                    keyword=kw,
                    pages_processed=count,
                )
                # Polite pause between consecutive searches
                await random_delay(
                    cfg.min_delay * 2,
                    cfg.max_delay * 2,
                )
        finally:
            await page.close()

        return results
