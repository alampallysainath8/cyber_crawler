"""Keyword detection and contextual snippet extraction for Renault monitoring.

Detects all Renault brand, product, and entity signals across crawled pages
and search results.  Each match records whether it was found via a search
query or a BFS crawl, enabling richer reporting.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Literal, Optional

from app.crawler.extractor import PageContent
from app.utils.helpers import truncate
from app.utils.logger import logger

# ── Keyword patterns ──────────────────────────────────────────────────────────
# All Renault / RNTBCI brand, product, and business-entity signals.
# All comparisons are case-insensitive.
_PATTERNS: list[re.Pattern[str]] = [
    # ── Core brand ────────────────────────────────────────────────────────────
    re.compile(r"\brenault\b", re.IGNORECASE),
    re.compile(r"\brntbci\b", re.IGNORECASE),
    re.compile(r"renault\.com", re.IGNORECASE),
    re.compile(r"\bgroupe\s+renault\b", re.IGNORECASE),
    re.compile(r"\brenault\s+group\b", re.IGNORECASE),
    # ── Products ──────────────────────────────────────────────────────────────
    re.compile(r"\brenault\s+kiger\b", re.IGNORECASE),
    re.compile(r"\brenault\s+duster\b", re.IGNORECASE),
    re.compile(r"\brenault\s+triber\b", re.IGNORECASE),
    re.compile(r"\brenault\s+kwid\b", re.IGNORECASE),
    re.compile(r"\brenault\s+clio\b", re.IGNORECASE),
    re.compile(r"\brenault\s+megane\b", re.IGNORECASE),
    re.compile(r"\brenault\s+captur\b", re.IGNORECASE),
    re.compile(r"\brenault\s+zoe\b", re.IGNORECASE),
    re.compile(r"\brenault\s+logan\b", re.IGNORECASE),
    re.compile(r"\brenault\s+sandero\b", re.IGNORECASE),
    # ── Business entities ─────────────────────────────────────────────────────
    re.compile(r"\brenault\s+nissan\b", re.IGNORECASE),
    re.compile(r"\brenault\s+india\b", re.IGNORECASE),
    re.compile(r"\brenault\s+technology\b", re.IGNORECASE),
    re.compile(r"\brenault\s+sport\b", re.IGNORECASE),
]

# ── Default search keywords (used by SearchAgent) ─────────────────────────────
DEFAULT_SEARCH_KEYWORDS: list[str] = [
    "renault",
    "rntbci",
    "renault kiger",
    "renault duster",
    "renault triber",
    "renault kwid",
    "renault nissan",
    "renault india",
    "groupe renault",
    "renault group",
]


@dataclass
class RenaultMatch:
    """A single Renault-related finding linked to a specific page."""

    url: str
    title: str
    matched_keyword: str
    snippet: str
    source_type: Literal["crawl", "search"] = "crawl"
    search_query: Optional[str] = None
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict:
        """Serialise to the canonical JSON output format."""
        return {
            "url": self.url,
            "title": self.title,
            "matched_keyword": self.matched_keyword,
            "snippet": self.snippet,
            "source_type": self.source_type,
            "search_query": self.search_query,
            "timestamp": self.timestamp,
        }


class RenaultParser:
    """Scans extracted page content for all Renault keyword patterns.

    Strategy
    --------
    1. Search the full flattened text first to detect any match.
    2. Also scan each extracted paragraph individually so snippets are
       more meaningful (paragraph context > raw text window).
    3. Each keyword pattern is reported at most once per page (dedup by
       the pattern's string key).
    """

    def parse(self, content: PageContent) -> list[RenaultMatch]:
        """Return a list of ``RenaultMatch`` objects found in *content*.

        Returns an empty list when no Renault-related content is detected.
        """
        matches: list[RenaultMatch] = []
        seen: set[str] = set()  # pattern keys already matched on this page

        # ── 1. Full-text scan ─────────────────────────────────────────────────
        for pattern in _PATTERNS:
            key = pattern.pattern
            if key in seen:
                continue
            hit = pattern.search(content.text)
            if hit:
                snippet = self._build_snippet(content.text, hit.start())
                matches.append(
                    RenaultMatch(
                        url=content.url,
                        title=content.title,
                        matched_keyword=hit.group(0),
                        snippet=snippet,
                    )
                )
                seen.add(key)
                logger.info(
                    "renault_match_found",
                    url=content.url,
                    keyword=hit.group(0),
                )

        # ── 2. Paragraph scan (richer snippets for unseen keywords) ───────────
        for para in content.paragraphs:
            for pattern in _PATTERNS:
                key = pattern.pattern
                if key in seen:
                    continue
                hit = pattern.search(para)
                if hit:
                    matches.append(
                        RenaultMatch(
                            url=content.url,
                            title=content.title,
                            matched_keyword=hit.group(0),
                            snippet=truncate(para, 500),
                        )
                    )
                    seen.add(key)
                    logger.info(
                        "renault_match_found_in_paragraph",
                        url=content.url,
                        keyword=hit.group(0),
                    )

        return matches

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _build_snippet(
        self, text: str, match_start: int, context_chars: int = 200
    ) -> str:
        """Extract a ±*context_chars* window around *match_start* in *text*."""
        start = max(0, match_start - context_chars)
        end = min(len(text), match_start + context_chars)
        return truncate(text[start:end].strip(), 500)
