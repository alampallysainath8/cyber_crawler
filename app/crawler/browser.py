"""Browser lifecycle management using Playwright async Chromium."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from playwright.async_api import (
    Browser,
    BrowserContext,
    Playwright,
    async_playwright,
)

from app.utils.config import Config
from app.utils.logger import logger


class BrowserManager:
    """Owns the Playwright Chromium browser and a single BrowserContext.

    Usage — context manager (recommended)::

        async with BrowserManager(config) as bm:
            page = await bm.context.new_page()
            ...

    Usage — manual::

        bm = BrowserManager(config)
        await bm.start()
        ...
        await bm.stop()

    Parameters
    ----------
    config:
        Application configuration.
    storage_state:
        Optional path to a Playwright storage-state JSON file.  When provided
        the context is initialised with the saved cookies and localStorage so
        the operator does not need to log in again.
    """

    def __init__(
        self,
        config: Config,
        storage_state: Optional[str | Path] = None,
    ) -> None:
        self._config = config
        self._storage_state: Optional[str] = (
            str(storage_state) if storage_state else None
        )
        self._playwright: Optional[Playwright] = None
        self._browser: Optional[Browser] = None
        self._context: Optional[BrowserContext] = None

    # ── Properties ────────────────────────────────────────────────────────────

    @property
    def context(self) -> BrowserContext:
        """Active BrowserContext.  Raises RuntimeError if not yet started."""
        if self._context is None:
            raise RuntimeError(
                "BrowserManager has not been started. "
                "Use 'async with BrowserManager(...)' or call await bm.start()."
            )
        return self._context

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    async def start(self) -> "BrowserManager":
        """Launch Chromium (headful) and create a configured BrowserContext."""
        cfg = self._config

        self._playwright = await async_playwright().start()

        logger.info("browser_launching", headless=False)
        self._browser = await self._playwright.chromium.launch(headless=False)

        ctx_kwargs: dict = {
            "user_agent": cfg.user_agent,
            "viewport": {
                "width": cfg.viewport_width,
                "height": cfg.viewport_height,
            },
            "ignore_https_errors": False,
        }

        if self._storage_state:
            ctx_kwargs["storage_state"] = self._storage_state
            logger.info("context_restoring_session", path=self._storage_state)

        self._context = await self._browser.new_context(**ctx_kwargs)
        logger.info("browser_started")
        return self

    async def stop(self) -> None:
        """Close context and browser, stop Playwright."""
        if self._context:
            await self._context.close()
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()
        logger.info("browser_stopped")

    # ── Context manager ───────────────────────────────────────────────────────

    async def __aenter__(self) -> "BrowserManager":
        return await self.start()

    async def __aexit__(self, *_: object) -> None:
        await self.stop()
