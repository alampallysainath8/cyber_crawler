"""Authentication manager: login, session save, session restore."""
from __future__ import annotations

import json
from pathlib import Path

from playwright.async_api import BrowserContext, Page

from app.utils.config import Config
from app.utils.logger import logger


class AuthManager:
    """Handles the full authentication lifecycle.

    Two execution modes
    -------------------
    **First run (no saved session)**
        1. Open the login URL in the visible browser window.
        2. Fill username and password from .env.
        3. Pause: operator solves CAPTCHA / 2FA manually.
        4. Submit the form and confirm redirect away from the login page.
        5. Persist cookies + storage state to ``data/session/auth.json``.

    **Subsequent runs (saved session exists)**
        1. Restore cookies from ``data/session/auth.json`` into the context.
        2. Navigate directly to the target URL — no login form interaction.
    """

    def __init__(self, config: Config) -> None:
        self._config = config
        self._session_path: Path = config.session_file

    # ── Session helpers ───────────────────────────────────────────────────────

    def session_exists(self) -> bool:
        """Return True when a non-empty session file is present on disk."""
        return (
            self._session_path.exists()
            and self._session_path.stat().st_size > 10
        )

    async def save_session(self, context: BrowserContext) -> None:
        """Persist cookies and localStorage to *data/session/auth.json*."""
        self._session_path.parent.mkdir(parents=True, exist_ok=True)
        await context.storage_state(path=str(self._session_path))
        logger.info("session_saved", path=str(self._session_path))

    async def load_session(self, context: BrowserContext) -> bool:
        """Restore cookies from the saved session file into *context*.

        Returns:
            ``True`` if cookies were loaded, ``False`` if the file is missing
            or empty.
        """
        if not self.session_exists():
            logger.warning("session_not_found", path=str(self._session_path))
            return False
        try:
            with open(self._session_path, "r", encoding="utf-8") as fh:
                state = json.load(fh)
            cookies = state.get("cookies", [])
            if cookies:
                await context.add_cookies(cookies)
                logger.info("session_loaded", cookie_count=len(cookies))
                return True
            logger.warning("session_empty", path=str(self._session_path))
            return False
        except Exception as exc:
            logger.error("session_load_failed", error=str(exc))
            return False

    # ── Login ─────────────────────────────────────────────────────────────────

    async def login(self, page: Page) -> bool:
        """Perform the interactive login sequence.

        The browser window is kept visible (headless=False) so the operator
        can solve any CAPTCHA or 2FA challenge that appears.  The tool
        deliberately does NOT attempt to bypass CAPTCHAs automatically.

        Returns:
            ``True`` on successful login (URL changed away from login page),
            ``False`` otherwise.
        """
        cfg = self._config
        logger.info("login_start", url=cfg.login_url)

        try:
            await page.goto(
                cfg.login_url,
                wait_until="domcontentloaded",
                timeout=cfg.crawl_timeout,
            )

            # Fill in credentials from .env
            await page.fill(cfg.username_selector, cfg.username)
            await page.fill(cfg.password_selector, cfg.password)
            logger.info("credentials_filled")

            # ── MANUAL CAPTCHA PAUSE ──────────────────────────────────────────
            # The browser window is open. The operator must:
            #   1. Solve any CAPTCHA / 2FA shown in the browser.
            #   2. Return to this terminal and press ENTER to submit.
            print("\n" + "=" * 62)
            print("  ACTION REQUIRED — MANUAL STEP")
            print("  ─────────────────────────────────────────────────────")
            print("  1. Look at the open browser window.")
            print("  2. If a CAPTCHA or 2FA prompt is visible, solve it now.")
            print("  3. Do NOT click the login button yet.")
            print("  4. Come back here and press ENTER when ready.")
            print("=" * 62 + "\n")
            input("  → Press ENTER to submit the login form: ")

            # Submit and wait for navigation away from login page.
            # SPAs (like skool.com) never reach "networkidle", so we wait for
            # the URL to change away from the login URL instead.
            await page.click(cfg.submit_selector)
            login_base = cfg.login_url.rstrip("/")
            try:
                # Wait up to 30 s for the URL to change away from the login page
                await page.wait_for_url(
                    lambda url: not url.rstrip("/").startswith(login_base),
                    timeout=cfg.crawl_timeout,
                )
            except Exception:
                # If URL never changed, fall through to the URL check below
                pass
            # Give the SPA a moment to settle after redirect
            await page.wait_for_load_state("domcontentloaded", timeout=10000)

            current_url = page.url

            if current_url.rstrip("/") == login_base or current_url.rstrip("/").startswith(login_base + "?"):
                logger.error(
                    "login_failed",
                    reason="Still on the login page after submit — check credentials or CAPTCHA.",
                )
                return False

            logger.info("login_success", redirect_url=current_url)
            return True

        except Exception as exc:
            logger.error("login_error", error=str(exc))
            return False
