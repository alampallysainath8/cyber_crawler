"""Central configuration.

Priority (highest → lowest)
---------------------------
1. Environment variables (CI / secrets manager)
2. ``config.yaml``  — primary user-facing config file at the project root
3. ``.env``         — optional legacy override
4. Hard-coded defaults inside this module

Typical workflow
----------------
Edit ``config.yaml`` to choose the active source profile and fill in
credentials.  The ``.env`` file (if present) can override individual
values without touching the YAML.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TypedDict

import yaml
from dotenv import load_dotenv

# .env is optional; it never overwrites already-set env vars
load_dotenv(override=False)

# Project root is three levels above this file: app/utils/config.py → root
BASE_DIR: Path = Path(__file__).resolve().parent.parent.parent
_YAML_PATH: Path = BASE_DIR / "config.yaml"


# ---------------------------------------------------------------------------
# Extra search-form field type
# ---------------------------------------------------------------------------

class SearchFormField(TypedDict):
    """One extra field to fill in the advanced search form.

    Attributes:
        selector: CSS selector that uniquely identifies the element.
        type:     ``"fill"`` (text input), ``"check"`` (checkbox),
                  or ``"select"`` (``<select>`` dropdown).
        value:    The value to set.  For ``check`` use ``"true"`` / ``"false"``.
                  Empty string means skip this field.
    """

    selector: str
    type: str   # "fill" | "check" | "select"
    value: str

# ---------------------------------------------------------------------------
# Internal YAML loader
# ---------------------------------------------------------------------------

def _load_yaml() -> dict[str, Any]:
    """Return the parsed config.yaml, or an empty dict if the file is absent."""
    if not _YAML_PATH.exists():
        return {}
    with open(_YAML_PATH, "r", encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def _active_profile(raw: dict[str, Any]) -> dict[str, Any]:
    """Return the settings dict for the currently selected profile."""
    name = raw.get("active_profile", "custom")
    profiles = raw.get("profiles", {})
    profile = profiles.get(name, {})
    if not profile:
        import warnings
        warnings.warn(
            f"config.yaml: profile '{name}' not found — using empty defaults.",
            stacklevel=4,
        )
    return profile


def _yaml_bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.lower() == "true"
    return default


# ---------------------------------------------------------------------------
# Config dataclass
# ---------------------------------------------------------------------------

@dataclass
class Config:
    """All runtime settings.

    Values are resolved at instantiation time from YAML → .env → defaults.
    Do not mutate fields after construction; call ``get_config()`` everywhere.
    """

    # ── Target ────────────────────────────────────────────────────────────────
    target_url: str = ""
    login_url: str = ""
    requires_auth: bool = True

    # ── Credentials ───────────────────────────────────────────────────────────
    username: str = ""
    password: str = ""

    # ── Paths ─────────────────────────────────────────────────────────────────
    session_file: Path = field(default_factory=lambda: BASE_DIR / "data/session/auth.json")
    results_file: Path = field(default_factory=lambda: BASE_DIR / "data/results/renault_mentions.json")
    screenshots_dir: Path = field(default_factory=lambda: BASE_DIR / "screenshots")

    # ── Allowed domains ───────────────────────────────────────────────────────
    allowed_domains: list[str] = field(default_factory=list)

    # ── Browser ───────────────────────────────────────────────────────────────
    headless: bool = False
    user_agent: str = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
    viewport_width: int = 1280
    viewport_height: int = 720

    # ── Crawl limits ──────────────────────────────────────────────────────────
    max_pages: int = 50
    crawl_timeout: int = 30000
    max_retries: int = 3
    min_delay: float = 1.5
    max_delay: float = 4.0

    # ── Login form CSS selectors ──────────────────────────────────────────────
    username_selector: str = 'input[name="username"]'
    password_selector: str = 'input[name="password"]'
    submit_selector: str = 'button[type="submit"]'

    # ── Login form accessible labels (Playwright MCP variant) ────────────────
    mcp_username_label: str = "Username"
    mcp_password_label: str = "Password"
    mcp_submit_label: str = "Log in"

    # ── Search ────────────────────────────────────────────────────────────────
    search_url: str = ""
    search_selector: str = 'input[name="q"]'
    search_submit_selector: str = ""
    next_page_selector: str = ""
    max_search_pages: int = 20
    enable_search: bool = True
    enable_crawl: bool = True
    search_keywords: list[str] = field(
        default_factory=lambda: [
            "renault", "rntbci", "renault kiger", "renault duster",
            "renault triber", "renault kwid", "renault nissan", "renault india",
        ]
    )
    # Extra advanced-search form fields filled before the submit click.
    # Each entry is a SearchFormField dict with keys: selector, type, value.
    search_form: list[SearchFormField] = field(default_factory=list)

    # ── Validation ────────────────────────────────────────────────────────────
    def validate(self) -> None:
        """Raise ``ValueError`` if required settings are missing."""
        missing: list[str] = []
        if not self.target_url:
            missing.append("target_url / TARGET_URL")
        if not self.allowed_domains:
            missing.append("allowed_domains / ALLOWED_DOMAINS")
        if self.requires_auth:
            if not self.username:
                missing.append("username / CRAWLER_USERNAME")
            if not self.password:
                missing.append("password / CRAWLER_PASSWORD")
        if missing:
            raise ValueError(
                "Missing required configuration:\n  • "
                + "\n  • ".join(missing)
                + "\nEdit config.yaml (or set the matching env-var) and retry."
            )


# ---------------------------------------------------------------------------
# Search-form field parser
# ---------------------------------------------------------------------------

def _parse_search_form(raw: Any) -> list[SearchFormField]:
    """Convert the YAML ``search_form`` list into typed ``SearchFormField`` dicts.

    Each YAML entry must have ``selector``, ``type``, and ``value`` keys.
    Entries with a missing selector or unsupported type are silently dropped.
    """
    if not raw or not isinstance(raw, list):
        return []
    result: list[SearchFormField] = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        selector = str(entry.get("selector", "")).strip()
        field_type = str(entry.get("type", "fill")).strip().lower()
        value = str(entry.get("value", ""))
        if not selector or field_type not in ("fill", "check", "select"):
            continue
        result.append(SearchFormField(selector=selector, type=field_type, value=value))
    return result


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------

def _build_config() -> Config:
    """Construct a Config by merging YAML → env → defaults."""
    raw = _load_yaml()
    profile = _active_profile(raw)
    crawl_cfg = raw.get("crawl", {})
    browser_cfg = raw.get("browser", {})
    output_cfg = raw.get("output", {})

    def _str(yaml_val: Any, env_key: str, default: str) -> str:
        env_val = os.getenv(env_key)
        if env_val is not None:
            return env_val
        if yaml_val is not None:
            return str(yaml_val)
        return default

    def _int(yaml_val: Any, env_key: str, default: int) -> int:
        env_val = os.getenv(env_key)
        if env_val is not None:
            return int(env_val)
        if yaml_val is not None:
            return int(yaml_val)
        return default

    def _float(yaml_val: Any, env_key: str, default: float) -> float:
        env_val = os.getenv(env_key)
        if env_val is not None:
            return float(env_val)
        if yaml_val is not None:
            return float(yaml_val)
        return default

    def _bool(yaml_val: Any, env_key: str, default: bool) -> bool:
        env_val = os.getenv(env_key)
        if env_val is not None:
            return env_val.lower() == "true"
        if yaml_val is not None:
            return _yaml_bool(yaml_val, default)
        return default

    def _list(yaml_val: Any, env_key: str, default: list[str]) -> list[str]:
        env_val = os.getenv(env_key)
        if env_val:
            return [v.strip() for v in env_val.split(",") if v.strip()]
        if yaml_val:
            if isinstance(yaml_val, list):
                return [str(v).strip() for v in yaml_val if str(v).strip()]
            return [v.strip() for v in str(yaml_val).split(",") if v.strip()]
        return default

    # Keywords: YAML top-level list takes priority over profile, then env
    yaml_keywords = raw.get("keywords", None)

    # Output paths
    results_rel = _str(output_cfg.get("results_file"), "RESULTS_FILE", "data/results/renault_mentions.json")
    session_rel = _str(output_cfg.get("session_file"), "SESSION_FILE", "data/session/auth.json")

    return Config(
        # Target
        target_url=_str(profile.get("target_url"), "TARGET_URL", ""),
        login_url=_str(profile.get("login_url"), "LOGIN_URL", ""),
        requires_auth=_bool(profile.get("requires_auth"), "REQUIRES_AUTH", True),
        # Credentials
        username=_str(profile.get("username"), "CRAWLER_USERNAME", ""),
        password=_str(profile.get("password"), "CRAWLER_PASSWORD", ""),
        # Paths
        results_file=BASE_DIR / results_rel,
        session_file=BASE_DIR / session_rel,
        screenshots_dir=BASE_DIR / "screenshots",
        # Allowed domains
        allowed_domains=_list(profile.get("allowed_domains"), "ALLOWED_DOMAINS", []),
        # Browser
        headless=_bool(browser_cfg.get("headless"), "HEADLESS", False),
        user_agent=_str(
            browser_cfg.get("user_agent"), "USER_AGENT",
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36",
        ),
        viewport_width=_int(browser_cfg.get("viewport_width"), "VIEWPORT_WIDTH", 1280),
        viewport_height=_int(browser_cfg.get("viewport_height"), "VIEWPORT_HEIGHT", 720),
        # Crawl limits
        max_pages=_int(crawl_cfg.get("max_pages"), "MAX_PAGES", 100),
        crawl_timeout=_int(crawl_cfg.get("timeout_ms"), "CRAWL_TIMEOUT", 30000),
        max_retries=_int(crawl_cfg.get("max_retries"), "MAX_RETRIES", 3),
        min_delay=_float(crawl_cfg.get("min_delay_seconds"), "MIN_DELAY", 1.5),
        max_delay=_float(crawl_cfg.get("max_delay_seconds"), "MAX_DELAY", 4.0),
        # Login selectors
        username_selector=_str(profile.get("username_selector"), "USERNAME_SELECTOR", 'input[name="username"]'),
        password_selector=_str(profile.get("password_selector"), "PASSWORD_SELECTOR", 'input[name="password"]'),
        submit_selector=_str(profile.get("submit_selector"), "SUBMIT_SELECTOR", 'button[type="submit"]'),
        # MCP labels
        mcp_username_label=_str(None, "MCP_USERNAME_LABEL", "Username"),
        mcp_password_label=_str(None, "MCP_PASSWORD_LABEL", "Password"),
        mcp_submit_label=_str(None, "MCP_SUBMIT_LABEL", "Log in"),
        # Search
        search_url=_str(profile.get("search_url"), "SEARCH_URL", ""),
        search_selector=_str(profile.get("search_selector"), "SEARCH_SELECTOR", 'input[name="q"]'),
        search_submit_selector=_str(profile.get("search_submit_selector"), "SEARCH_SUBMIT_SELECTOR", ""),
        next_page_selector=_str(profile.get("next_page_selector"), "NEXT_PAGE_SELECTOR", ""),
        max_search_pages=_int(crawl_cfg.get("max_search_pages"), "MAX_SEARCH_PAGES", 20),
        enable_search=_bool(crawl_cfg.get("enable_search"), "ENABLE_SEARCH", True),
        enable_crawl=_bool(crawl_cfg.get("enable_crawl"), "ENABLE_CRAWL", True),
        search_keywords=_list(
            yaml_keywords,
            "SEARCH_KEYWORDS",
            ["renault", "rntbci", "renault kiger", "renault duster",
             "renault triber", "renault kwid", "renault nissan", "renault india"],
        ),
        search_form=_parse_search_form(profile.get("search_form")),
    )


_config: Config | None = None


def get_config() -> Config:
    """Return the application-wide Config singleton."""
    global _config
    if _config is None:
        _config = _build_config()
    return _config


def reload_config() -> Config:
    """Force re-read of config.yaml / .env (useful in tests)."""
    global _config
    _config = _build_config()
    return _config
