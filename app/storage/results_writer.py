"""Persists Renault match results to a JSON file.

Output format
-------------
The file written by ``write_report`` is a structured JSON object::

    {
      "meta": {
        "crawl_start": "<ISO-8601>",
        "crawl_end":   "<ISO-8601>",
        "pages_visited": 42,
        "total_matches": 15,
        "keywords_searched": ["renault", ...],
        "target_url": "https://..."
      },
      "summary": {
        "by_keyword": {"renault": 8, "rntbci": 3, ...},
        "by_source":  {"https://example.com/page": 5, ...}
      },
      "matches": [ { ...RenaultMatch fields... }, ... ]
    }

The legacy ``write_all`` method is preserved for backward compatibility and
writes a plain JSON array of match objects.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from app.parser.renault_parser import RenaultMatch
from app.utils.logger import logger


class ResultsWriter:
    """Writes and updates the JSON results file."""

    def __init__(self, output_path: Path) -> None:
        self._path = output_path
        self._path.parent.mkdir(parents=True, exist_ok=True)

    # ── Enhanced structured report ────────────────────────────────────────────

    def write_report(
        self,
        matches: list[RenaultMatch],
        *,
        crawl_start: str,
        pages_visited: int,
        keywords_searched: list[str],
        target_url: str,
    ) -> None:
        """Write a full structured report: meta + summary + matches.

        Parameters
        ----------
        matches:
            All ``RenaultMatch`` objects collected during the run.
        crawl_start:
            ISO-8601 timestamp recorded at job start.
        pages_visited:
            Total number of pages visited (crawl + search combined).
        keywords_searched:
            Ordered list of keywords that were submitted to the search box.
        target_url:
            The ``TARGET_URL`` from configuration.
        """
        crawl_end = datetime.now(timezone.utc).isoformat()

        # ── Summary aggregations ──────────────────────────────────────────────
        by_keyword: dict[str, int] = {}
        by_source: dict[str, int] = {}
        for m in matches:
            kw_key = m.matched_keyword.lower()
            by_keyword[kw_key] = by_keyword.get(kw_key, 0) + 1
            by_source[m.url] = by_source.get(m.url, 0) + 1

        report = {
            "meta": {
                "crawl_start": crawl_start,
                "crawl_end": crawl_end,
                "pages_visited": pages_visited,
                "total_matches": len(matches),
                "keywords_searched": keywords_searched,
                "target_url": target_url,
            },
            "summary": {
                "by_keyword": dict(
                    sorted(by_keyword.items(), key=lambda kv: -kv[1])
                ),
                "by_source": dict(
                    sorted(by_source.items(), key=lambda kv: -kv[1])
                ),
            },
            "matches": [m.to_dict() for m in matches],
        }

        with open(self._path, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=2, ensure_ascii=False)

        logger.info(
            "report_written",
            path=str(self._path),
            total_matches=len(matches),
            pages_visited=pages_visited,
        )

    # ── Legacy flat-array writer (kept for backward compatibility) ────────────

    def write_all(self, matches: list[RenaultMatch]) -> None:
        """Overwrite the results file with a flat JSON array of *matches*."""
        data = [m.to_dict() for m in matches]
        with open(self._path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, ensure_ascii=False)
        logger.info(
            "results_written", path=str(self._path), total_records=len(data)
        )

    def append(self, match: RenaultMatch) -> None:
        """Append a single *match* to the existing results file.

        Creates the file (as an empty array) if it does not yet exist.
        """
        existing: list[dict] = []
        if self._path.exists():
            try:
                with open(self._path, "r", encoding="utf-8") as fh:
                    existing = json.load(fh)
                    # Handle both legacy flat-array and new structured format
                    if isinstance(existing, dict):
                        existing = existing.get("matches", [])
            except (json.JSONDecodeError, OSError):
                existing = []

        existing.append(match.to_dict())
        with open(self._path, "w", encoding="utf-8") as fh:
            json.dump(existing, fh, indent=2, ensure_ascii=False)

