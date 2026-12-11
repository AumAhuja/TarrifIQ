"""Playwright browser extraction utilities with anti-bot/CAPTCHA detection (never bypasses)."""

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional
from playwright.sync_api import sync_playwright, Page, TimeoutError as PlaywrightTimeoutError


BLOCK_INDICATORS = [
    "captcha",
    "verify you are human",
    "cloudflare",
    "access denied",
    "forbidden",
    "bot protection",
    "请拖动滑块",
    "验证码",
]


@dataclass
class BrowserSessionResult:
    url: str
    success: bool
    blocked: bool = False
    block_reason: Optional[str] = None
    page_title: str = ""
    visible_text: str = ""
    tables: List[List[List[str]]] = field(default_factory=list)
    captured_json: List[Dict[str, Any]] = field(default_factory=list)
    error: Optional[str] = None


def detect_access_block(page_content: str, title: str = "") -> Optional[str]:
    combined = f"{title}\n{page_content}".lower()
    for indicator in BLOCK_INDICATORS:
        if indicator in combined:
            return f"Portal presented access control or verification gate ('{indicator}'). Automated bypass is prohibited."
    return None


def extract_visible_tables(page: Page) -> List[List[List[str]]]:
    return page.evaluate(
        """() => {
            const tables = Array.from(document.querySelectorAll('table'));
            return tables.map(table => {
                const rows = Array.from(table.querySelectorAll('tr'));
                return rows.map(row =>
                    Array.from(row.querySelectorAll('th, td')).map(c => c.innerText.trim())
                ).filter(r => r.some(cell => cell.length > 0));
            }).filter(t => t.length > 0);
        }"""
    )


def run_browser_task(
    url: str,
    interaction_fn: Optional[Callable[[Page], None]] = None,
    headless: bool = True,
    timeout_ms: int = 25000,
    retries: int = 2,
) -> BrowserSessionResult:
    """
    Launch Chromium via Playwright, navigate to URL, optionally execute interaction_fn,
    capture JSON XHR responses and DOM tables, and stop immediately if blocked/CAPTCHAed.
    """
    last_error: Optional[str] = None
    for attempt in range(retries + 1):
        captured_json: List[Dict[str, Any]] = []
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=headless)
                context = browser.new_context(
                    viewport={"width": 1366, "height": 900},
                    user_agent=(
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
                    ),
                )
                page = context.new_page()
                page.set_default_timeout(timeout_ms)

                def _on_response(response):
                    try:
                        ct = response.headers.get("content-type", "")
                        if "application/json" in ct and response.status == 200:
                            data = response.json()
                            captured_json.append({"url": response.url, "data": data})
                    except Exception:
                        pass

                page.on("response", _on_response)
                page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
                try:
                    page.wait_for_load_state("networkidle", timeout=min(timeout_ms, 10000))
                except PlaywrightTimeoutError:
                    pass

                title = page.title()
                body_text = page.inner_text("body") if page.locator("body").count() else ""
                block_reason = detect_access_block(body_text, title)
                if block_reason:
                    browser.close()
                    return BrowserSessionResult(
                        url=page.url,
                        success=False,
                        blocked=True,
                        block_reason=block_reason,
                        page_title=title,
                        visible_text=body_text[:2000],
                    )

                if interaction_fn is not None:
                    interaction_fn(page)
                    try:
                        page.wait_for_load_state("networkidle", timeout=8000)
                    except PlaywrightTimeoutError:
                        pass
                    body_text = page.inner_text("body") if page.locator("body").count() else ""
                    block_reason = detect_access_block(body_text, page.title())
                    if block_reason:
                        browser.close()
                        return BrowserSessionResult(
                            url=page.url,
                            success=False,
                            blocked=True,
                            block_reason=block_reason,
                            page_title=page.title(),
                            visible_text=body_text[:2000],
                        )

                tables = extract_visible_tables(page)
                final_url = page.url
                final_title = page.title()
                browser.close()
                return BrowserSessionResult(
                    url=final_url,
                    success=True,
                    page_title=final_title,
                    visible_text=body_text,
                    tables=tables,
                    captured_json=captured_json,
                )
        except Exception as exc:
            last_error = f"Attempt {attempt + 1} failed: {exc}"

    return BrowserSessionResult(url=url, success=False, error=last_error)
