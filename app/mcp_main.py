"""Renault Monitor POC — Playwright MCP entry point.

This is the MCP-variant of the crawler.  It replaces direct Playwright
async API calls with calls to the @playwright/mcp Node.js MCP server.

Usage
-----
First run (fresh login required)::

    python -m app.mcp_main --login

Subsequent runs (browser always re-authenticates at startup because
@playwright/mcp does not persist HttpOnly cookies)::

    python -m app.mcp_main

Differences from app/main.py
------------------------------
| Aspect              | app/main.py (Python Playwright) | app/mcp_main.py (MCP)         |
|---------------------|----------------------------------|-------------------------------|
| Browser control     | playwright.async_api             | @playwright/mcp via stdio MCP |
| Element targeting   | CSS selectors                    | Accessible name (aria-label)  |
| Session persistence | Playwright storage_state JSON    | Not persisted (login per run) |
| HTML parsing        | page.content() → BeautifulSoup   | browser_evaluate → BS4        |
| Link extraction     | eval_on_selector_all             | browser_snapshot regex        |
| CAPTCHA handling    | Manual pause (same as MCP)       | Manual pause (same)           |
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from dataclasses import dataclass

from app.mcp.auth import MCPAuthManager
from app.mcp.browser_client import MCPBrowserClient
from app.mcp.crawler import MCPCrawler, MCPPageContent
from app.parser.renault_parser import RenaultMatch, RenaultParser
from app.storage.database import ResultsDatabase
from app.storage.results_writer import ResultsWriter
from app.utils.config import get_config
from app.utils.helpers import truncate
from app.utils.logger import logger


# ── Renault detection on MCPPageContent ───────────────────────────────────────

def _parse_mcp_content(content: MCPPageContent, parser: RenaultParser) -> list[RenaultMatch]:
    """Adapt MCPPageContent → fake PageContent shape that RenaultParser expects."""
    from app.crawler.extractor import PageContent
    pc = PageContent(
        url=content.url,
        title=content.title,
        text=content.text,
        paragraphs=content.paragraphs,
        tables=[],
        links=[{"href": u, "text": ""} for u in content.links],
        metadata={},
        timestamp=content.timestamp,
    )
    return parser.parse(pc)


# ── Per-page callback ─────────────────────────────────────────────────────────

async def _handle_page(
    content: MCPPageContent,
    url: str,
    parser: RenaultParser,
    db: ResultsDatabase,
    writer: ResultsWriter,
) -> None:
    """Scan *content* for Renault keywords and persist any new matches."""
    matches = _parse_mcp_content(content, parser)
    added = db.add_many(matches)
    if added:
        writer.write_all(db.results)
        logger.info("mcp_results_updated", new_matches=added, total=len(db))


# ── Main ──────────────────────────────────────────────────────────────────────

async def main(force_login: bool = False) -> None:
    """Orchestrate MCP-based authentication, crawling, and result storage.

    Full execution flow
    -------------------
    1. Load and validate configuration from .env.
    2. Start the @playwright/mcp subprocess — a headful Chromium browser opens.
    3. Perform login (credentials filled via MCP accessibility tools).
       Pause for operator to solve any CAPTCHA / 2FA in the browser window.
    4. BFS-crawl authenticated pages within allowed domains.
       Per page: get HTML via JS eval → BeautifulSoup → Renault parser → JSON.
    5. Write final results to data/results/renault_mentions.json and exit.

    Session note
    ------------
    Unlike the Python Playwright variant, @playwright/mcp does not expose a
    storage-state save/restore mechanism for HttpOnly cookies.  Therefore
    this variant always logs in at startup and keeps the browser session
    alive for the entire crawl.  Use ``--login`` if a previous run left a
    stale browser process.
    """
    config = get_config()
    config.validate()

    auth    = MCPAuthManager(config)
    parser  = RenaultParser()
    db      = ResultsDatabase()
    writer  = ResultsWriter(config.results_file)
    config.screenshots_dir.mkdir(parents=True, exist_ok=True)

    logger.info("mcp_mode_starting", target=config.target_url)

    async with MCPBrowserClient(config) as browser:
        # ── Phase 1: Authentication ───────────────────────────────────────────
        logged_in = await auth.login(browser)
        if not logged_in:
            logger.error("mcp_startup_aborted", reason="Login failed.")
            sys.exit(1)

        # ── Phase 2: BFS crawl ────────────────────────────────────────────────
        crawler = MCPCrawler(browser, config)

        async def page_callback(content: MCPPageContent, url: str) -> None:
            await _handle_page(content, url, parser, db, writer)

        await crawler.crawl(
            start_urls=[config.target_url],
            on_page_callback=page_callback,
        )

    # ── Summary ───────────────────────────────────────────────────────────────
    writer.write_all(db.results)
    logger.info(
        "mcp_crawl_complete",
        pages_visited=len(crawler.visited),
        renault_matches=len(db),
        results_file=str(config.results_file),
    )


# ── CLI ───────────────────────────────────────────────────────────────────────

def _parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        description="Renault Monitor POC — Playwright MCP variant",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python -m app.mcp_main           # standard run (always logs in)\n"
            "  python -m app.mcp_main --login   # alias, same behaviour\n\n"
            "Use 'python -m app.main' for the Python Playwright variant\n"
            "that supports session persistence.\n"
        ),
    )
    ap.add_argument(
        "--login",
        action="store_true",
        help="(No-op in MCP mode — login always happens at startup.)",
    )
    return ap.parse_args()


if __name__ == "__main__":
    args = _parse_args()
    asyncio.run(main(force_login=args.login))
