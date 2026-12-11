"""HTML extraction using Requests and BeautifulSoup."""

from dataclasses import dataclass, field
from typing import Dict, List, Optional
from urllib.parse import urljoin
import requests
from bs4 import BeautifulSoup


DEFAULT_HEADERS = {
    "User-Agent": "TradeLens-ComplianceEngine/1.0 (+https://github.com/tradelens; research-and-compliance)",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}


@dataclass
class ExtractedHTML:
    url: str
    status_code: int
    title: str
    text: str
    tables: List[List[List[str]]] = field(default_factory=list)
    links: List[Dict[str, str]] = field(default_factory=list)


def fetch_and_parse_html(url: str, timeout: int = 20, headers: Optional[Dict[str, str]] = None) -> ExtractedHTML:
    req_headers = {**DEFAULT_HEADERS, **(headers or {})}
    resp = requests.get(url, headers=req_headers, timeout=timeout)
    resp.raise_for_status()

    soup = BeautifulSoup(resp.text, "lxml")
    title = soup.title.get_text(strip=True) if soup.title else ""

    tables: List[List[List[str]]] = []
    for table in soup.find_all("table"):
        parsed_rows: List[List[str]] = []
        for tr in table.find_all("tr"):
            cells = [cell.get_text(" ", strip=True) for cell in tr.find_all(["th", "td"])]
            if any(cells):
                parsed_rows.append(cells)
        if parsed_rows:
            tables.append(parsed_rows)

    links: List[Dict[str, str]] = []
    for a in soup.find_all("a", href=True):
        href = urljoin(url, a["href"])
        label = a.get_text(" ", strip=True)
        links.append({"label": label, "url": href})

    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    text = "\n".join(line.strip() for line in soup.get_text("\n").splitlines() if line.strip())

    return ExtractedHTML(
        url=resp.url,
        status_code=resp.status_code,
        title=title,
        text=text,
        tables=tables,
        links=links,
    )
