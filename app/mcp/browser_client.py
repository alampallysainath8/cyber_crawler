"""Playwright MCP browser client.

Architecture overview
---------------------
Instead of importing ``playwright.async_api`` directly, this module starts
the ``@playwright/mcp`` Node.js process as a subprocess and communicates
with it via the MCP (Model Context Protocol) stdio transport.

    ┌──────────────────────────────────────────────────────────┐
    │  Python process (this code)                              │
    │                                                          │
    │  MCPBrowserClient                                        │
    │     │  mcp.ClientSession (Python MCP SDK)               │
    │     │  stdio  ← JSON-RPC messages →  stdio              │
    └─────┼────────────────────────────────────────────────────┘
          │
    ┌─────▼────────────────────────────────────────────────────┐
    │  @playwright/mcp  (Node.js subprocess, npx)              │
    │  Manages its own Chromium instance via Playwright        │
    └──────────────────────────────────────────────────────────┘

Key difference from Python Playwright API
------------------------------------------
- Elements are identified by **accessible name / aria label** (natural
  language), not CSS selectors.  The MCP server uses accessibility
  snapshots to locate elements at call time.
- Raw HTML is not directly exposed.  Page content is retrieved via the
  accessibility snapshot (structured text) or via ``browser_evaluate``
  (runs arbitrary JS inside the page).
- Session persistence (saving/restoring HttpOnly cookies) is not built
  into @playwright/mcp.  The browser stays alive for the duration of the
  ``async with`` block, so login only needs to happen once per process.
"""
from __future__ import annotations

import re
from typing import Any, Optional

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from app.utils.config import Config
from app.utils.logger import logger

# Regex to extract Markdown-style links produced by browser_snapshot:
#   [Link text](https://example.com/page)
_SNAPSHOT_LINK_RE = re.compile(r'\[[^\]]*\]\((https?://[^)]+)\)')


class MCPBrowserClient:
    """Async context manager wrapping the @playwright/mcp MCP server.

    One instance == one headful Chromium browser session for the life of
    the ``async with`` block.

    Usage::

        async with MCPBrowserClient(config) as browser:
            await browser.navigate("https://example.com/login")
            await browser.fill("Username", "alice")
            await browser.fill("Password", "s3cr3t")
            await browser.click("Log in")
    """

    def __init__(self, config: Config) -> None:
        self._config = config
        self._session: Optional[ClientSession] = None
        self._stdio_cm = None
        self._last_url: str = ""

    # ── Context manager ───────────────────────────────────────────────────────

    async def __aenter__(self) -> "MCPBrowserClient":
        """Start the @playwright/mcp subprocess and open an MCP session."""
        server_params = StdioServerParameters(
            command="npx",
            args=[
                "--yes",                      # auto-install if needed
                "@playwright/mcp@latest",
                "--browser", "chromium",
                "--headless=false",            # visible for manual CAPTCHA
                f"--viewport-size={self._config.viewport_width},{self._config.viewport_height}",
            ],
        )
        self._stdio_cm = stdio_client(server_params)
        read, write = await self._stdio_cm.__aenter__()

        self._session = ClientSession(read, write)
        await self._session.__aenter__()
        await self._session.initialize()

        logger.info("mcp_browser_connected")
        return self

    async def __aexit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        """Close the browser and the MCP session."""
        if self._session:
            try:
                await self._call("browser_close", {})
            except Exception:
                pass
            await self._session.__aexit__(exc_type, exc_val, exc_tb)
        if self._stdio_cm:
            await self._stdio_cm.__aexit__(exc_type, exc_val, exc_tb)
        logger.info("mcp_browser_disconnected")

    # ── Internal helper ───────────────────────────────────────────────────────

    async def _call(self, tool: str, params: dict) -> str:
        """Invoke an MCP tool and return all text content joined as a string.

        Raises:
            RuntimeError: if the MCP server returns an error response.
        """
        assert self._session is not None, "MCPBrowserClient is not started."
        result = await self._session.call_tool(tool, params)
        if result.isError:
            raise RuntimeError(
                f"MCP tool '{tool}' failed: "
                + str([getattr(c, "text", c) for c in result.content])
            )
        parts = [c.text for c in result.content if hasattr(c, "text")]
        return "\n".join(parts)

    # ── Navigation ────────────────────────────────────────────────────────────

    async def navigate(self, url: str) -> bool:
        """Navigate to *url*.

        Returns:
            ``True`` on success, ``False`` on MCP-level error.
        """
        try:
            await self._call("browser_navigate", {"url": url})
            self._last_url = url
            logger.info("mcp_page_loaded", url=url)
            return True
        except Exception as exc:
            logger.error("mcp_navigate_failed", url=url, error=str(exc))
            return False

    @property
    def url(self) -> str:
        """The URL most recently passed to :meth:`navigate`."""
        return self._last_url

    # ── Content ───────────────────────────────────────────────────────────────

    async def snapshot(self) -> str:
        """Return the **accessibility snapshot** of the current page.

        The snapshot is a structured text representation of the page:
        - Headings, paragraphs, lists, tables, links, form fields …
        - Links appear as ``[label](url)``
        - Inputs appear as ``textbox "Label" [ref=eN]``

        This is the primary way @playwright/mcp exposes page content.
        Use it instead of raw HTML.
        """
        return await self._call("browser_snapshot", {})

    async def get_page_text(self) -> str:
        """Return a plain-text representation of the current page content."""
        return await self.snapshot()

    async def get_links(self) -> list[str]:
        """Extract all absolute URLs from the current page snapshot.

        Parses the Markdown-style ``[text](url)`` links that
        ``browser_snapshot`` emits.
        """
        snap = await self.snapshot()
        urls = _SNAPSHOT_LINK_RE.findall(snap)
        return list(dict.fromkeys(urls))  # deduplicate, preserve order

    async def evaluate(self, js_expression: str) -> str:
        """Run *js_expression* in the page context and return the result.

        Useful for retrieving data not accessible via the accessibility
        snapshot (e.g. raw HTML, cookies, custom DOM properties).

        Example::

            html = await browser.evaluate("document.documentElement.outerHTML")
        """
        return await self._call("browser_evaluate", {"expression": js_expression})

    async def get_html(self) -> str:
        """Return the rendered outer HTML of the current page via JS eval."""
        return await self.evaluate("document.documentElement.outerHTML")

    # ── Form interaction ──────────────────────────────────────────────────────

    async def fill(self, element_label: str, value: str) -> None:
        """Type *value* into the field whose accessible name is *element_label*.

        The @playwright/mcp server locates the element using the
        accessibility snapshot, so *element_label* must match the field's
        aria-label, placeholder, or associated <label> text.

        Example::

            await browser.fill("Username", "alice")
            await browser.fill("Password", "s3cr3t")
        """
        await self._call("browser_type", {"element": element_label, "text": value})
        logger.debug("mcp_field_filled", element=element_label)

    async def click(self, element_label: str) -> None:
        """Click the element whose accessible name is *element_label*.

        Example::

            await browser.click("Log in")
            await browser.click("Submit")
        """
        await self._call("browser_click", {"element": element_label})
        logger.debug("mcp_element_clicked", element=element_label)

    # ── Screenshot ────────────────────────────────────────────────────────────

    async def screenshot(self) -> bytes | None:
        """Capture a screenshot and return the raw PNG bytes.

        Note: @playwright/mcp returns the screenshot as a base64-encoded
        image content block.  Returns ``None`` on failure.
        """
        assert self._session is not None
        try:
            result = await self._session.call_tool("browser_screenshot", {})
            for block in result.content:
                if hasattr(block, "data"):      # ImageContent block
                    import base64
                    return base64.b64decode(block.data)
        except Exception as exc:
            logger.warning("mcp_screenshot_failed", error=str(exc))
        return None
