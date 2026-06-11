"""Shared utility helpers: URL validation, domain checks, delays, text."""
from __future__ import annotations

import asyncio
import random
import re
from urllib.parse import urlparse


# ── URL helpers ───────────────────────────────────────────────────────────────

def is_valid_url(url: str) -> bool:
    """Return True if *url* has a valid http/https scheme and a non-empty host."""
    try:
        parsed = urlparse(url)
        return parsed.scheme in ("http", "https") and bool(parsed.netloc)
    except Exception:
        return False


def get_domain(url: str) -> str:
    """Extract the netloc (host[:port]) from *url*."""
    try:
        return urlparse(url).netloc
    except Exception:
        return ""


def is_allowed_domain(url: str, allowed_domains: list[str]) -> bool:
    """Return True if *url*'s domain matches or is a subdomain of any allowed domain.

    Examples::
        is_allowed_domain("https://sub.example.com/page", ["example.com"]) → True
        is_allowed_domain("https://evil.com/page", ["example.com"])        → False
    """
    domain = get_domain(url)
    if not domain:
        return False
    for allowed in allowed_domains:
        if domain == allowed or domain.endswith(f".{allowed}"):
            return True
    return False


_BINARY_EXTENSIONS = frozenset(
    [
        ".pdf", ".zip", ".tar", ".gz", ".7z", ".rar",
        ".exe", ".msi", ".dmg", ".deb", ".rpm",
        ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
        ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".svg", ".ico", ".webp",
        ".mp3", ".mp4", ".avi", ".mov", ".mkv", ".wmv", ".flv",
    ]
)


def is_binary_url(url: str) -> bool:
    """Return True if *url* appears to point to a downloadable binary file."""
    path = urlparse(url).path.lower()
    return any(path.endswith(ext) for ext in _BINARY_EXTENSIONS)


# ── Async delay ───────────────────────────────────────────────────────────────

async def random_delay(min_seconds: float = 1.0, max_seconds: float = 3.0) -> None:
    """Sleep for a uniformly random duration within [min_seconds, max_seconds]."""
    await asyncio.sleep(random.uniform(min_seconds, max_seconds))


# ── Text helpers ──────────────────────────────────────────────────────────────

def sanitize_text(text: str) -> str:
    """Collapse consecutive whitespace in *text* into single spaces."""
    return re.sub(r"\s+", " ", text).strip()


def truncate(text: str, max_length: int = 500) -> str:
    """Return *text* truncated to *max_length* characters, appending '…' if cut."""
    if len(text) <= max_length:
        return text
    return text[:max_length] + "…"
