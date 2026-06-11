"""MCP-based authentication manager.

Key difference from app/auth/login.py
--------------------------------------
The Python Playwright version targets form fields via CSS selectors.
This version uses **accessible element labels** because @playwright/mcp
locates elements via the accessibility tree, not the DOM.

Configure the labels in .env with MCP_* variables (see .env.example).
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

from app.mcp.browser_client import MCPBrowserClient
from app.utils.config import Config
from app.utils.logger import logger


class MCPAuthManager:
    """Performs login using the Playwright MCP browser client.

    Session persistence note
    ------------------------
    @playwright/mcp manages its own Chromium instance.  HttpOnly cookies
    (used by most auth sessions) cannot be extracted via JavaScript.
    Instead, this manager saves the accessible (non-HttpOnly) cookies as
    a fallback, and re-logins if the session appears expired.

    Since the MCP browser stays alive for the full duration of a run,
    **login only needs to happen once per process** — the session is
    maintained in memory for the entire crawl without needing to persist
    and reload cookies.
    """

    def __init__(self, config: Config) -> None:
        self._config = config

    async def login(self, browser: MCPBrowserClient) -> bool:
        """Perform the interactive login flow.

        Steps:
            1. Navigate to LOGIN_URL.
            2. Fill username and password using accessibility labels.
            3. Pause for manual CAPTCHA / 2FA.
            4. Submit the form.
            5. Verify redirect away from the login page.

        Returns:
            ``True`` on successful login, ``False`` otherwise.
        """
        cfg = self._config
        logger.info("mcp_login_start", url=cfg.login_url)

        try:
            # 1. Load the login page
            if not await browser.navigate(cfg.login_url):
                return False

            # 2. Show the accessibility snapshot so the operator (or developer)
            #    can confirm the correct label names for the target site.
            snap = await browser.snapshot()
            logger.info("mcp_login_snapshot_length", chars=len(snap))

            # 3. Fill credentials via MCP (targets elements by accessible name)
            #    Common labels: "Username", "Email", "Email address",
            #                   "Password", "Log in", "Sign in", "Login"
            #    Override MCP_USERNAME_LABEL / MCP_PASSWORD_LABEL / MCP_SUBMIT_LABEL
            #    in .env if the target site uses different labels.
            username_label = cfg.mcp_username_label
            password_label = cfg.mcp_password_label
            submit_label   = cfg.mcp_submit_label

            await browser.fill(username_label, cfg.username)
            await browser.fill(password_label, cfg.password)
            logger.info("mcp_credentials_filled",
                        username_label=username_label,
                        password_label=password_label)

            # 4. ── MANUAL CAPTCHA PAUSE ───────────────────────────────────────
            print("\n" + "=" * 62)
            print("  ACTION REQUIRED — MANUAL STEP")
            print("  ─────────────────────────────────────────────────────")
            print("  1. Look at the open browser window.")
            print("  2. Solve any CAPTCHA / 2FA prompt shown there.")
            print("  3. Do NOT click the login button yet.")
            print("  4. Come back here and press ENTER when ready.")
            print("=" * 62 + "\n")
            input("  → Press ENTER to submit the login form: ")

            # 5. Submit
            await browser.click(submit_label)
            await asyncio.sleep(3)  # allow the redirect to settle

            # 6. Verify we are no longer on the login page
            current = browser.url
            login_base = cfg.login_url.rstrip("/")
            if current.rstrip("/") == login_base or current.rstrip("/").startswith(login_base + "?"):
                logger.error("mcp_login_failed", reason="Still on login page after submit.")
                return False

            logger.info("mcp_login_success", redirect_url=current)
            return True

        except Exception as exc:
            logger.error("mcp_login_error", error=str(exc))
            return False

    async def is_still_authenticated(self, browser: MCPBrowserClient) -> bool:
        """Heuristic: navigate to TARGET_URL and check we are not redirected
        to the login page.

        Returns:
            ``True`` if the session appears valid, ``False`` otherwise.
        """
        cfg = self._config
        await browser.navigate(cfg.target_url)
        await asyncio.sleep(2)
        current = browser.url
        on_login = cfg.login_url.rstrip("/") in current
        if on_login:
            logger.warning("mcp_session_expired", redirected_to=current)
        return not on_login
