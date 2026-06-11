# Cyber Crawler â€” Authenticated Web Crawler POC

A Python-based **authenticated web crawler** that logs into a protected website,
crawls pages breadth-first, searches for configurable keyword patterns, and saves
every finding to a structured JSON report.

Built as a **legitimate defensive cybersecurity / brand-monitoring proof-of-concept**.  
It does **not** bypass CAPTCHAs â€” it pauses and lets the operator solve them manually.

> **Demo target:** `skool.com` â€” searching for Generative AI / LLM community mentions.  
> Change `TARGET_URL`, `LOGIN_URL`, `ALLOWED_DOMAINS`, and keywords to point at any site.

---

## Table of Contents

1. [What it does](#1-what-it-does)
2. [Architecture & Logic Flow](#2-architecture--logic-flow)
3. [Project Structure](#3-project-structure)
4. [Prerequisites](#4-prerequisites)
5. [Setup with uv (recommended)](#5-setup-with-uv-recommended)
6. [Setup with pip (alternative)](#6-setup-with-pip-alternative)
7. [Configuration](#7-configuration)
8. [First Run â€” Manual Login + CAPTCHA](#8-first-run--manual-login--captcha)
9. [Subsequent Runs â€” Session Reuse](#9-subsequent-runs--session-reuse)
10. [Running the Crawler](#10-running-the-crawler)
11. [Output Format](#11-output-format)
12. [Keyword Detection Logic](#12-keyword-detection-logic)
13. [Error Handling & Screenshots](#13-error-handling--screenshots)
14. [Security Design](#14-security-design)
15. [Extending the Project](#15-extending-the-project)
16. [Troubleshooting](#16-troubleshooting)

---

## 1. What it does

| Step | What happens |
|------|-------------|
| **Auth** | Opens a real Chromium browser, fills login credentials from `.env`, pauses for CAPTCHA, submits the form |
| **Session Save** | Persists cookies and localStorage to `data/session/auth.json` |
| **Session Reuse** | On the next run the saved session is restored â€” no login form interaction |
| **BFS Crawl** | Visits pages breadth-first, restricted to configured allowed domains, up to `MAX_PAGES` |
| **Extract** | Waits for JS rendering, then pulls title, visible text, paragraphs, tables, links, and meta tags |
| **Detect** | Scans each page for all configured regex keyword patterns |
| **Store** | Appends matches to `data/results/renault_mentions.json` in real time |

---

## 2. Architecture & Logic Flow

```
â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”
â”‚                         app/main.py                         â”‚
â”‚                       (orchestrator)                        â”‚
â””â”€â”€â”€â”€â”€â”€â”¬â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜
       â”‚
       â–¼
â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”     Session exists?
â”‚  AuthManager         â”‚â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”
â”‚  app/auth/login.py   â”‚  NO                                 â”‚ YES
â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜                                     â”‚
       â”‚                                                     â”‚
       â–¼  (first run)                                        â–¼  (subsequent runs)
  â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”   â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”
  â”‚ 1. Open browser (headful)          â”‚   â”‚ Load cookies from              â”‚
  â”‚ 2. Navigate to LOGIN_URL           â”‚   â”‚ data/session/auth.json         â”‚
  â”‚ 3. Fill username / password        â”‚   â”‚ into BrowserContext            â”‚
  â”‚ 4. â”€â”€ PAUSE â”€â”€ operator solves     â”‚   â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜
  â”‚    CAPTCHA in the browser window   â”‚                â”‚
  â”‚ 5. Press ENTER in terminal         â”‚                â”‚
  â”‚ 6. Wait for URL to leave login     â”‚                â”‚
  â”‚ 7. Save session â†’ auth.json        â”‚                â”‚
  â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜                â”‚
                       â”‚                                â”‚
                       â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”¬â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜
                                      â”‚
                                      â–¼
                          â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”
                          â”‚  Navigator (BFS loop)  â”‚
                          â”‚  app/crawler/          â”‚
                          â”‚  navigator.py          â”‚
                          â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”¬â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜
                                      â”‚  for each URL in queue
                                      â–¼
                          â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”
                          â”‚  ContentExtractor      â”‚
                          â”‚  app/crawler/          â”‚
                          â”‚  extractor.py          â”‚
                          â”‚  wait load â†’ networkidleâ”‚
                          â”‚  BeautifulSoup + lxml  â”‚
                          â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”¬â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜
                                      â”‚
                                      â–¼
                          â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”
                          â”‚  RenaultParser         â”‚
                          â”‚  app/parser/           â”‚
                          â”‚  renault_parser.py     â”‚
                          â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”¬â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜
                                      â”‚  match found?
                                      â–¼
                          â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”
                          â”‚  ResultsDatabase +     â”‚
                          â”‚  ResultsWriter         â”‚
                          â”‚  app/storage/          â”‚
                          â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜
                                      â”‚
                                      â–¼
                          data/results/renault_mentions.json
```

### Component responsibilities

| Module | Responsibility |
|--------|---------------|
| `app/main.py` | Entry point; wires all components together |
| `app/auth/login.py` | Login form, CAPTCHA pause, URL-based redirect detection, session save/load |
| `app/crawler/browser.py` | Playwright browser + context lifecycle |
| `app/crawler/navigator.py` | BFS page traversal, retry, link extraction |
| `app/crawler/extractor.py` | Waits for JS render, HTML â†’ structured `PageContent` via BeautifulSoup |
| `app/parser/renault_parser.py` | Regex scan â†’ `RenaultMatch` objects |
| `app/storage/database.py` | In-memory deduplication store |
| `app/storage/results_writer.py` | Write/append JSON output file |
| `app/utils/config.py` | Load all settings from `.env` |
| `app/utils/helpers.py` | URL validation, domain check, delays, text utils |
| `app/utils/logger.py` | Structured logging via structlog |

---

## 3. Project Structure

```
renault-monitor-poc/
â”‚
â”œâ”€â”€ app/
â”‚   â”œâ”€â”€ auth/
â”‚   â”‚   â””â”€â”€ login.py            # AuthManager â€” login, session save/load
â”‚   â”œâ”€â”€ crawler/
â”‚   â”‚   â”œâ”€â”€ browser.py          # BrowserManager â€” Playwright lifecycle
â”‚   â”‚   â”œâ”€â”€ navigator.py        # Navigator â€” BFS crawl, link extraction
â”‚   â”‚   â””â”€â”€ extractor.py        # ContentExtractor â€” wait + HTML parsing
â”‚   â”œâ”€â”€ parser/
â”‚   â”‚   â””â”€â”€ renault_parser.py   # RenaultParser â€” keyword detection
â”‚   â”œâ”€â”€ storage/
â”‚   â”‚   â”œâ”€â”€ database.py         # ResultsDatabase â€” in-memory dedup store
â”‚   â”‚   â””â”€â”€ results_writer.py   # ResultsWriter â€” JSON persistence
â”‚   â”œâ”€â”€ utils/
â”‚   â”‚   â”œâ”€â”€ config.py           # Config dataclass loaded from .env
â”‚   â”‚   â”œâ”€â”€ helpers.py          # URL, domain, delay, text utilities
â”‚   â”‚   â””â”€â”€ logger.py           # structlog setup
â”‚   â””â”€â”€ main.py                 # CLI entry point
â”‚
â”œâ”€â”€ data/
â”‚   â”œâ”€â”€ session/
â”‚   â”‚   â””â”€â”€ auth.json           # Auto-generated â€” saved Playwright session
â”‚   â””â”€â”€ results/
â”‚       â””â”€â”€ renault_mentions.json  # Auto-generated â€” crawl findings
â”‚
â”œâ”€â”€ screenshots/                # Auto-generated â€” failure screenshots
â”œâ”€â”€ pyproject.toml              # Project metadata + dependencies (uv)
â”œâ”€â”€ requirements.txt            # Flat dependency list (pip fallback)
â”œâ”€â”€ .env.example                # Template â€” copy to .env and fill in
â”œâ”€â”€ .gitignore
â””â”€â”€ README.md

```

---

## 4. Prerequisites

| Requirement | Minimum version | Check |
|-------------|----------------|-------|
| Python | 3.11+ | `python --version` |
| uv | any recent | `uv --version` |
| Git | any | `git --version` |

**Install uv** (if not already installed):

```powershell
# Windows (PowerShell) â€” via winget
winget install --id=astral-sh.uv -e

# OR via pip
pip install uv

# OR via the official installer script
powershell -ExecutionPolicy Bypass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

```bash
# macOS / Linux
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Verify: `uv --version`

---

## 5. Setup with uv (recommended)

`uv` is a fast, all-in-one Python package manager. It replaces `pip`, `venv`,
and `pip-tools` with a single tool and is **10â€“100Ã— faster** than pip.

### Step 1 â€” Clone the project

```bash
git clone <repo-url>
cd renault-monitor-poc
```

### Step 2 â€” Create the virtual environment and install all dependencies

```bash
uv sync
```

This single command:
- Creates `.venv/` in the project directory
- Reads `pyproject.toml` and installs every dependency (playwright, beautifulsoup4,
  lxml, python-dotenv, structlog, aiofiles, mcp)
- Is reproducible â€” everyone on the team gets identical package versions

### Step 3 â€” Install the Playwright Chromium browser binary

```bash
uv run playwright install chromium
```

> On Linux, if you see "Host system is missing dependencies":
> ```bash
> uv run playwright install-deps chromium
> ```

### Step 4 â€” Configure the environment

```bash
# Windows (PowerShell)
Copy-Item .env.example .env

# macOS / Linux
cp .env.example .env
```

Open `.env` in your editor and fill in your credentials and target URL.  
See [Configuration](#7-configuration) for all available settings.

---

### Running with uv

All commands are prefixed with `uv run` â€” no need to activate the venv manually.

```bash
# First run â€” performs login, saves session, then crawls
uv run python -m app.main --login

# All subsequent runs â€” reuses saved session, skips login
uv run python -m app.main

# Help
uv run python -m app.main --help
```

> **Windows note:** always run these commands from inside the
> `renault-monitor-poc/` directory (where `pyproject.toml` lives).

---

## 6. Setup with pip (alternative)

If you prefer the classic pip + venv workflow:

### Step 1 â€” Create a virtual environment

```powershell
# Windows (PowerShell) â€” use py launcher to pick the right version
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

```bash
# macOS / Linux
python3 -m venv .venv
source .venv/bin/activate
```

### Step 2 â€” Install dependencies

```bash
pip install -r requirements.txt
```

### Step 3 â€” Install Playwright browser

```bash
playwright install chromium
```

### Step 4 â€” Configure

```bash
cp .env.example .env   # fill in your credentials
```

### Running with pip

```powershell
# Windows â€” run from inside renault-monitor-poc/
python -m app.main --login   # first run
python -m app.main           # subsequent runs
```

> On Windows, if `python` resolves to the wrong version use the explicit path:
> ```powershell
> $p = ".\.venv\Scripts\python.exe"
> & $p -m app.main --login
> ```

---

## 7. Configuration

All settings live in `.env`. **Never commit `.env` to version control.**

```dotenv
# â”€â”€ Target â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
TARGET_URL=https://www.skool.com/search/top?q=generative%20ai
LOGIN_URL=https://www.skool.com/login

# â”€â”€ Credentials â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
CRAWLER_USERNAME=your_email@example.com
CRAWLER_PASSWORD=your_password

# â”€â”€ Allowed Domains â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
ALLOWED_DOMAINS=skool.com

# â”€â”€ Login Form CSS Selectors â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
USERNAME_SELECTOR=input[type="email"]
PASSWORD_SELECTOR=input[type="password"]
SUBMIT_SELECTOR=button[type="submit"]

# â”€â”€ Crawl Limits â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
MAX_PAGES=10
CRAWL_TIMEOUT=30000
MAX_RETRIES=3
MIN_DELAY=2.0
MAX_DELAY=5.0
```

### Full settings reference

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `TARGET_URL` | **Yes** | â€” | Authenticated page to start crawling from |
| `LOGIN_URL` | **Yes** | â€” | URL of the login form |
| `CRAWLER_USERNAME` | **Yes** | â€” | Your account username / email |
| `CRAWLER_PASSWORD` | **Yes** | â€” | Your account password |
| `ALLOWED_DOMAINS` | **Yes** | â€” | Comma-separated domains the crawler may visit |
| `SESSION_FILE` | No | `data/session/auth.json` | Where to save the session |
| `RESULTS_FILE` | No | `data/results/renault_mentions.json` | Where to write results |
| `USER_AGENT` | No | Chrome 120 UA string | Browser user-agent header |
| `VIEWPORT_WIDTH` | No | `1280` | Browser viewport width (px) |
| `VIEWPORT_HEIGHT` | No | `720` | Browser viewport height (px) |
| `MAX_PAGES` | No | `50` | Maximum pages to crawl per run |
| `CRAWL_TIMEOUT` | No | `30000` | Navigation timeout in milliseconds |
| `MAX_RETRIES` | No | `3` | Retry attempts per URL on failure |
| `MIN_DELAY` | No | `1.0` | Minimum inter-request delay (seconds) |
| `MAX_DELAY` | No | `3.0` | Maximum inter-request delay (seconds) |
| `USERNAME_SELECTOR` | No | `input[name="username"]` | CSS selector for username input |
| `PASSWORD_SELECTOR` | No | `input[name="password"]` | CSS selector for password input |
| `SUBMIT_SELECTOR` | No | `button[type="submit"]` | CSS selector for submit button |

### Finding login selectors

Open DevTools (F12) on the target site's login page, inspect the form fields,
and copy their CSS selectors into `.env`:

```dotenv
USERNAME_SELECTOR=input[type="email"]    # skool.com
PASSWORD_SELECTOR=input[type="password"]
SUBMIT_SELECTOR=button[type="submit"]
```

---

## 8. First Run â€” Manual Login + CAPTCHA

On the first run there is no saved session, so the tool performs a full interactive login.

```bash
uv run python -m app.main --login
```

**Step-by-step walkthrough:**

1. A Chromium browser window opens and navigates to `LOGIN_URL`.
2. The username and password fields are filled automatically from `.env`.
3. The terminal prints:

   ```
   â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•
     ACTION REQUIRED â€” MANUAL STEP
     â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
     1. Look at the open browser window.
     2. If a CAPTCHA or 2FA prompt is visible, solve it now.
     3. Do NOT click the login button yet.
     4. Come back here and press ENTER when ready.
   â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•

     â†’ Press ENTER to submit the login form:
   ```

4. Switch to the browser â€” check for CAPTCHA or 2FA. Solve if present.
5. Return to the terminal and press **ENTER**.
6. The login button is clicked; the crawler waits for the URL to leave the login page.
7. Session cookies are saved to `data/session/auth.json`.
8. Crawling begins immediately on `TARGET_URL`.

> **Why manual CAPTCHA?**  
> Automated CAPTCHA solving is deliberately **not** implemented.  This tool is
> designed for legitimate, authorized monitoring â€” the operator is always in the loop.

---

## 9. Subsequent Runs â€” Session Reuse

Once `data/session/auth.json` exists the tool skips the login form entirely:

```bash
uv run python -m app.main
```

Internally:
1. `AuthManager.session_exists()` returns `True`.
2. `BrowserManager` restores cookies from `data/session/auth.json`.
3. The crawler navigates directly to `TARGET_URL` â€” already authenticated.

### When does the session expire?

Sessions expire based on the target site's cookie policy (typically hours to days).
When expired the crawler lands on the login page instead of authenticated content.
Force a fresh login:

```bash
uv run python -m app.main --login
```

---

## 10. Running the Crawler

### Quick reference

| Command | What it does |
|---------|-------------|
| `uv run python -m app.main --login` | Fresh login + crawl (first run or expired session) |
| `uv run python -m app.main` | Reuse saved session + crawl (normal operation) |
| `uv run python -m app.main --help` | Show CLI flags |

### What you see during a run

```
2026-06-03T09:00:53Z [info] session_reuse_mode
2026-06-03T09:00:53Z [info] browser_launching   headless=False
2026-06-03T09:00:54Z [info] browser_started
2026-06-03T09:00:54Z [info] login_skipped       reason='Valid saved session loaded.'
2026-06-03T09:00:55Z [info] page_visited        url='https://www.skool.com/search/top?q=generative%20ai'
2026-06-03T09:01:05Z [info] extraction_success  text_chars=33473  paragraphs=1
2026-06-03T09:01:05Z [info] renault_match_found keyword='AI agents'  url='https://...'
2026-06-03T09:01:05Z [info] renault_match_found keyword='ChatGPT'    url='https://...'
2026-06-03T09:01:05Z [info] results_written     total_records=4
2026-06-03T09:01:05Z [info] crawl_progress      visited=1  queued=72  max_pages=10
...
2026-06-03T09:04:20Z [info] crawl_complete      pages_visited=10  results_file=data/results/renault_mentions.json
```

---

## 11. Output Format

Results are written to `data/results/renault_mentions.json`.
The file is updated **after every page** that yields new matches â€” partial results
are preserved even if the crawl is interrupted.

### Real output example (from skool.com demo run)

```json
[
  {
    "url": "https://www.skool.com/search/top?q=generative%20ai",
    "title": "AI Launchpad",
    "matched_keyword": "AI agents",
    "snippet": "Welcome to The AI LaunchPad This isn't another AI community where people share ChatGPT tips and call it a day. This is where you come to build real things. AI agents that work. Projects you can show. Skills that get you hired or get you clients.",
    "timestamp": "2026-06-03T09:04:29.287059+00:00"
  },
  {
    "url": "https://www.skool.com/search/top?q=generative%20ai",
    "title": "AI Launchpad",
    "matched_keyword": "LLM",
    "snippet": "Schema passed to LLM â†“ LLM reads: - User question - Available tools - Tool schema â†“ LLM decides: \"Need a tool?\" â”œâ”€ NO â†’ Generate normal answer â””â”€ YES â†’ LLM generates tool call example: { \"name\":\"add\", \"arguments\":{...} }",
    "timestamp": "2026-06-03T09:04:29.287668+00:00"
  },
  {
    "url": "https://www.skool.com/the-agent-lab-3899",
    "title": "AI Launchpad",
    "matched_keyword": "AI tools",
    "snippet": "Built with TypeScript, it offers a robust structure for integrating various AI tools with MCP servers and clients. Imagine rapidly deploying a new AI service that seamlessly interacts with both ChatGPT and Claude.",
    "timestamp": "2026-06-03T09:04:37.020513+00:00"
  }
]
```

### Field descriptions

| Field | Description |
|-------|-------------|
| `url` | Full URL of the page where the match was found |
| `title` | `<title>` tag text of the page |
| `matched_keyword` | The exact text that triggered the match (preserves original casing) |
| `snippet` | ~200 character context window around the match |
| `timestamp` | ISO 8601 UTC timestamp of when the match was recorded |

---

## 12. Keyword Detection Logic

Patterns are defined in `app/parser/renault_parser.py`. All comparisons are
**case-insensitive**. The demo configuration includes both brand-monitoring and
AI-signal patterns:

| Pattern | Type | Detects |
|---------|------|---------|
| `\brenault\b` | Brand | Any standalone mention of "Renault" |
| `renault\.com` | Brand | References to the renault.com domain |
| `\bgroupe\s+renault\b` | Brand | French corporate name |
| `\brenault\s+group\b` | Brand | English corporate name |
| `\bgenerative\s+ai\b` | AI Signal | Generative AI mentions |
| `\bai\s+agent[s]?\b` | AI Signal | AI agent references |
| `\bchat\s*gpt\b` | AI Signal | ChatGPT mentions |
| `\bllm[s]?\b` | AI Signal | Large Language Model references |
| `\bprompt\s+engineering\b` | AI Signal | Prompt engineering mentions |
| `\bai\s+tool[s]?\b` | AI Signal | AI tool references |

**Scan strategy:**
1. The full flattened page text is scanned first (catches everything).
2. Individual `<p>` paragraphs are also scanned â€” their context yields richer snippets.
3. Each pattern is reported **at most once per page** to avoid duplicates.

To add new patterns, append entries to `_PATTERNS` in `app/parser/renault_parser.py`:
```python
re.compile(r"\byour\s+keyword\b", re.IGNORECASE),
```

---

## 13. Error Handling & Screenshots

| Scenario | Action |
|----------|--------|
| Navigation failure | Retried up to `MAX_RETRIES` times with exponential backoff (2s, 4s, 8s) |
| All retries exhausted | URL is logged as failed and skipped |
| Page content extraction fails | Screenshot saved to `screenshots/failed_XXXX.png` |
| Login redirects back to login page | Logged as error, process exits with code 1 |
| Session file corrupt / missing | Falls back to fresh login |
| Browser / page closed unexpectedly | Logged and crawl loop exits gracefully |

Screenshots are saved with a short hex hash of the URL in the filename so
multiple failures do not overwrite each other.

---

## 14. Security Design

- **No hardcoded credentials** â€” all secrets loaded from `.env` at runtime.
- **Domain allow-list** â€” the crawler refuses to follow links outside `ALLOWED_DOMAINS`.
- **Binary file filter** â€” URLs ending in `.pdf`, `.exe`, `.zip`, etc. are skipped.
- **No CAPTCHA bypass** â€” CAPTCHAs are solved manually by the operator.
- **Session file excluded from git** â€” `data/session/` is in `.gitignore`.
- **URL validation** â€” every URL is checked for `http/https` scheme and non-empty host.
- **Randomised delays** â€” inter-request delays between `MIN_DELAY` and `MAX_DELAY` seconds.
- **Page limit** â€” `MAX_PAGES` caps total pages per run.

---

## 15. Extending the Project

### Point at a different website

1. Copy `.env.example` to `.env`
2. Update these variables:

```dotenv
TARGET_URL=https://your-target-site.com/dashboard
LOGIN_URL=https://your-target-site.com/login
ALLOWED_DOMAINS=your-target-site.com
USERNAME_SELECTOR=input[name="email"]
PASSWORD_SELECTOR=input[name="password"]
SUBMIT_SELECTOR=button[type="submit"]
```

3. Open DevTools on the login page to find the correct CSS selectors.

### Add more keyword patterns

Edit `app/parser/renault_parser.py`:

```python
_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\byour\s+brand\b", re.IGNORECASE),
    re.compile(r"yourdomain\.com", re.IGNORECASE),
    # ... existing patterns
]
```

### Export results to CSV

```python
import csv, json

with open("data/results/renault_mentions.json") as f:
    data = json.load(f)

with open("results.csv", "w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(f, fieldnames=data[0].keys())
    writer.writeheader()
    writer.writerows(data)
```

### Schedule recurring crawls

**Windows Task Scheduler (PowerShell):**
```powershell
$action = New-ScheduledTaskAction -Execute "uv" `
  -Argument "run python -m app.main" `
  -WorkingDirectory "C:\path\to\renault-monitor-poc"
$trigger = New-ScheduledTaskTrigger -RepetitionInterval (New-TimeSpan -Hours 6) -Once -At (Get-Date)
Register-ScheduledTask -TaskName "CyberCrawler" -Action $action -Trigger $trigger
```

**Linux cron:**
```cron
0 */6 * * *  cd /path/to/renault-monitor-poc && uv run python -m app.main
```

---

## 16. Troubleshooting

| Problem | Cause | Fix |
|---------|-------|-----|
| `TARGET_URL is required` | `.env` not created | Copy `.env.example` â†’ `.env` and fill in all required values |
| `No module named 'app'` | Wrong working directory | Run from inside `renault-monitor-poc/` (where `pyproject.toml` lives) |
| Browser opens then closes instantly | Wrong `LOGIN_URL` | Verify the login URL is correct in `.env` |
| Crawler lands on login page | Session expired | Run with `--login` flag to get a fresh session |
| Login form fields not filled | Wrong CSS selectors | Open DevTools on the login page and update `USERNAME_SELECTOR` / `PASSWORD_SELECTOR` |
| `playwright install chromium` fails | No internet / permission | Run as administrator; check firewall |
| `No module named 'greenlet._greenlet'` | Broken binary | `uv run pip install --force-reinstall greenlet playwright` |
| `Couldn't find lxml tree builder` | Broken lxml binary | `uv run pip install --force-reinstall lxml` |
| Extraction returns empty results | SPA not fully rendered | Increase `CRAWL_TIMEOUT` in `.env` (try `45000`) |
| Login timeout on SPA sites | Site never reaches networkidle | Already handled â€” crawler uses URL-change detection instead |

---

*This tool is provided for defensive cybersecurity and brand-monitoring purposes only.  
Always ensure you have explicit written authorisation before crawling any website.*

