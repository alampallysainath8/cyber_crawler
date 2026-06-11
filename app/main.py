"""Renault Monitor POC — application entry point.

Usage
-----
First run (no saved session / force fresh login)::

    python -m app.main --login

Subsequent runs (reuse saved session)::

    python -m app.main

Run flags
---------
--login         Force a new login, ignoring any previously saved session.
--no-search     Skip the keyword-search phase.
--no-crawl      Skip the BFS crawl phase.
--keywords      Comma-separated list of keywords to search (overrides .env).
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import datetime, timezone
from pathlib import Path

from playwright.async_api import Page

from app.auth.login import AuthManager
from app.crawler.browser import BrowserManager
from app.crawler.extractor import ContentExtractor
from app.crawler.navigator import Navigator
from app.crawler.search_agent import SearchAgent
from app.parser.renault_parser import RenaultMatch, RenaultParser
from app.storage.database import ResultsDatabase
from app.storage.results_writer import ResultsWriter
from app.utils.config import get_config
from app.utils.logger import logger


# ── Per-page callback ─────────────────────────────────────────────────────────

async def _handle_page(
    page: Page,
    url: str,
    extractor: ContentExtractor,
    parser: RenaultParser,
    db: ResultsDatabase,
    writer: ResultsWriter,
    screenshots_dir: Path,
    source_type: str = "crawl",
    search_query: str | None = None,
) -> None:
    """Extract content from *page*, parse for Renault mentions, persist results.

    *source_type* and *search_query* are forwarded to every ``RenaultMatch``
    so the final report distinguishes crawl findings from search findings.
    """
    content = await extractor.extract(page)

    if content is None:
        shot_name = f"failed_{hash(url) & 0xFFFF:04x}.png"
        shot_path = screenshots_dir / shot_name
        try:
            await page.screenshot(path=str(shot_path))
            logger.warning("screenshot_saved_on_failure", path=str(shot_path), url=url)
        except Exception as exc:
            logger.error("screenshot_failed", url=url, error=str(exc))
        return

    # Tag every match with the source phase
    raw_matches = parser.parse(content)
    tagged: list[RenaultMatch] = []
    for m in raw_matches:
        tagged.append(
            RenaultMatch(
                url=m.url,
                title=m.title,
                matched_keyword=m.matched_keyword,
                snippet=m.snippet,
                source_type=source_type,  # type: ignore[arg-type]
                search_query=search_query,
                timestamp=m.timestamp,
            )
        )

    added = db.add_many(tagged)
    if added:
        writer.write_all(db.results)
        logger.info("results_updated", new_matches=added, total_stored=len(db))


# ── Main orchestrator ─────────────────────────────────────────────────────────

async def main(
    force_login: bool = False,
    run_search: bool = True,
    run_crawl: bool = True,
    keywords_override: list[str] | None = None,
) -> None:
    """Orchestrate authentication → search → crawl → extraction → report.

    Execution flow
    --------------
    1. Load configuration from .env.
    2. Authenticate (fresh login or session restore).
    3. [Search phase]  For each keyword, open the site's search box, submit,
       and paginate through all results pages, extracting Renault signals.
    4. [Crawl phase]   BFS-crawl from TARGET_URL within allowed domains.
    5. Write a structured JSON report to ``data/results/renault_mentions.json``.
    """
    config = get_config()
    config.validate()

    crawl_start = datetime.now(timezone.utc).isoformat()

    auth = AuthManager(config)
    extractor = ContentExtractor()
    parser = RenaultParser()
    db = ResultsDatabase()
    writer = ResultsWriter(config.results_file)
    screenshots_dir = config.screenshots_dir
    screenshots_dir.mkdir(parents=True, exist_ok=True)

    # ── Decide session mode ───────────────────────────────────────────────────
    use_saved_session = not force_login and auth.session_exists()

    if use_saved_session:
        logger.info("session_reuse_mode", session_path=str(config.session_file))
        storage_state: Path | None = config.session_file
    else:
        logger.info("fresh_login_mode")
        storage_state = None

    # ── Resolve phases ────────────────────────────────────────────────────────
    do_search = run_search and config.enable_search
    do_crawl = run_crawl and config.enable_crawl
    keywords = keywords_override or config.search_keywords

    # ── Browser + phases ──────────────────────────────────────────────────────
    search_agent: SearchAgent | None = None
    navigator: Navigator | None = None
    pages_visited = 0

    async with BrowserManager(config, storage_state=storage_state) as bm:

        # ── Phase 0: Authentication ───────────────────────────────────────────
        if not use_saved_session:
            page = await bm.context.new_page()
            logged_in = await auth.login(page)

            if logged_in:
                # Screenshot the post-login state for the operator's record
                shot_path = screenshots_dir / "login_success.png"
                try:
                    await page.screenshot(path=str(shot_path), full_page=True)
                    logger.info("screenshot_login_success", path=str(shot_path))
                except Exception:
                    pass

            await page.close()

            if not logged_in:
                logger.error(
                    "startup_aborted",
                    reason="Login failed — check credentials and CAPTCHA.",
                )
                sys.exit(1)

            await auth.save_session(bm.context)
        else:
            logger.info("login_skipped", reason="Valid saved session loaded.")

        # ── Phase 1: Keyword search ───────────────────────────────────────────
        search_pages_total = 0
        if do_search:
            logger.info(
                "search_phase_start",
                keywords=keywords,
                max_pages_per_keyword=config.max_search_pages,
            )
            search_agent = SearchAgent(bm.context, config)

            for kw in keywords:
                page = await bm.context.new_page()
                try:
                    # Capture kw by default-argument to avoid late-binding
                    async def search_callback(
                        p: Page, url: str, _kw: str = kw
                    ) -> None:
                        await _handle_page(
                            p, url, extractor, parser, db, writer,
                            screenshots_dir,
                            source_type="search",
                            search_query=_kw,
                        )

                    count = await search_agent.search_keyword(
                        page, kw, search_callback
                    )
                finally:
                    await page.close()

                search_pages_total += count
                logger.info("search_keyword_done", keyword=kw, pages=count)

            pages_visited += search_pages_total
            logger.info(
                "search_phase_complete",
                total_pages=search_pages_total,
                matches_so_far=len(db),
            )
        else:
            logger.info("search_phase_skipped")

        # ── Phase 2: BFS crawl ────────────────────────────────────────────────
        if do_crawl:
            logger.info(
                "crawl_phase_start",
                start_url=config.target_url,
                max_pages=config.max_pages,
            )
            navigator = Navigator(bm.context, config)

            async def crawl_callback(page: Page, url: str) -> None:
                await _handle_page(
                    page, url, extractor, parser, db, writer, screenshots_dir,
                    source_type="crawl",
                )

            await navigator.crawl(
                start_urls=[config.target_url],
                on_page_callback=crawl_callback,
            )
            pages_visited += len(navigator.visited)
            logger.info(
                "crawl_phase_complete",
                pages_visited=len(navigator.visited),
                matches_so_far=len(db),
            )
        else:
            logger.info("crawl_phase_skipped")

    # ── Final structured report ───────────────────────────────────────────────
    writer.write_report(
        db.results,
        crawl_start=crawl_start,
        pages_visited=pages_visited,
        keywords_searched=keywords,
        target_url=config.target_url,
    )
    logger.info(
        "run_complete",
        pages_visited=pages_visited,
        renault_matches=len(db),
        results_file=str(config.results_file),
    )


# ── CLI ───────────────────────────────────────────────────────────────────────

def _parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        description="Renault Monitor — authenticated web crawler & search agent",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python -m app.main                          # full run (search + crawl)\n"
            "  python -m app.main --login                  # force fresh login\n"
            "  python -m app.main --no-crawl               # search only\n"
            "  python -m app.main --no-search              # crawl only\n"
            '  python -m app.main --keywords "renault,rntbci"  # custom keywords\n'
        ),
    )
    ap.add_argument(
        "--login",
        action="store_true",
        help="Force a new login, ignoring any saved session.",
    )
    ap.add_argument(
        "--no-search",
        action="store_true",
        help="Skip the keyword-search phase.",
    )
    ap.add_argument(
        "--no-crawl",
        action="store_true",
        help="Skip the BFS crawl phase.",
    )
    ap.add_argument(
        "--keywords",
        type=str,
        default="",
        help="Comma-separated keywords to search (overrides SEARCH_KEYWORDS in .env).",
    )
    return ap.parse_args()


if __name__ == "__main__":
    args = _parse_args()
    kw_override = (
        [k.strip() for k in args.keywords.split(",") if k.strip()]
        if args.keywords
        else None
    )
    asyncio.run(
        main(
            force_login=args.login,
            run_search=not args.no_search,
            run_crawl=not args.no_crawl,
            keywords_override=kw_override,
        )
    )

