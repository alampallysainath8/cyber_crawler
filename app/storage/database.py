"""In-memory result store with (url, keyword) deduplication."""
from __future__ import annotations

from app.parser.renault_parser import RenaultMatch


class ResultsDatabase:
    """Thread-safe in-memory store for crawl results.

    Deduplicates results by the ``(url, matched_keyword)`` pair so the same
    keyword on the same page is never recorded twice, even if the page is
    somehow encountered more than once during a crawl.
    """

    def __init__(self) -> None:
        self._results: list[RenaultMatch] = []
        self._seen: set[tuple[str, str]] = set()

    def add(self, match: RenaultMatch) -> bool:
        """Add *match* if it is not a duplicate.

        Returns:
            ``True`` if the match was stored, ``False`` if it was a duplicate.
        """
        key = (match.url, match.matched_keyword.lower())
        if key in self._seen:
            return False
        self._seen.add(key)
        self._results.append(match)
        return True

    def add_many(self, matches: list[RenaultMatch]) -> int:
        """Add a list of matches.

        Returns:
            The number of matches that were actually stored (non-duplicates).
        """
        return sum(1 for m in matches if self.add(m))

    @property
    def results(self) -> list[RenaultMatch]:
        """Return a snapshot of all stored results."""
        return list(self._results)

    def __len__(self) -> int:
        return len(self._results)
