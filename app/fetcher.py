"""Feed fetching, RSS/Atom parsing, URL validation, and signal classification."""

from __future__ import annotations

import hashlib
import html
import ipaddress
import logging
import re
from calendar import timegm
from datetime import datetime, timezone
from html.parser import HTMLParser
from typing import Any
from urllib.parse import quote_plus, urlparse

import feedparser
import httpx

from app.config import settings

logger = logging.getLogger("cloudpulse.fetcher")

USER_AGENT = "Mozilla/5.0 (compatible; CloudPulse-InfraMonitor/1.0)"

SIGNAL_PATTERNS: dict[str, re.Pattern[str]] = {
    "security": re.compile(
        r"\b(cve-\d{4}-\d+|vulnerabilit\w*|zero[- ]day|security\s+(advisory|update|bulletin|fix|patch)|"
        r"psirt|pan-sa-\d+|zero\s+trust|waf\b|ddos|ransomware|exploit|privilege\s+escalation|tls\s+1\.\d|"
        r"secrets?\s+manager|iam\s+polic|encryption\s+at\s+rest)\b",
        re.IGNORECASE,
    ),
    "breaking": re.compile(
        r"\b(deprecat\w*|end[- ]of[- ](life|support)|eol\b|eos\b|retir(ing|ement|ed)|"
        r"breaking\s+change|sunset\w*|migration\s+required|discontinu\w*|removed\s+support)\b",
        re.IGNORECASE,
    ),
    "ga": re.compile(
        r"\b(generally\s+available|general\s+availability|\bga\b|now\s+available|"
        r"announcing|introducing|public\s+preview|launch(es|ing|ed)|new\s+feature)\b",
        re.IGNORECASE,
    ),
    "release": re.compile(
        r"(\bv\d+\.\d+(?:\.\d+)?\b|\b\d+\.\d+\.\d+\b|\brelease\s+notes\b|\bchangelog\b|\bversion\s+\d+\.\d+\b|\bfirmware\s+(upgrade|update|release)\b|\bhotfix\b)",
        re.IGNORECASE,
    ),
}


class _HTMLStripper(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._chunks: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style"}:
            self._skip_depth += 1
        elif tag in {"p", "br", "li", "div", "tr", "h1", "h2", "h3", "h4"}:
            self._chunks.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style"} and self._skip_depth > 0:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            self._chunks.append(data)

    def get_text(self) -> str:
        raw = html.unescape("".join(self._chunks))
        return re.sub(r"\s+", " ", raw).strip()


def clean_html(raw_html: str | None, max_length: int = 360) -> str:
    if not raw_html:
        return ""
    stripper = _HTMLStripper()
    try:
        stripper.feed(raw_html)
        text = stripper.get_text()
    except Exception:
        text = re.sub(r"<[^>]+>", " ", html.unescape(raw_html))
        text = re.sub(r"\s+", " ", text).strip()

    if len(text) <= max_length:
        return text
    truncated = text[:max_length].rsplit(" ", 1)[0].rstrip(".,;:-")
    return f"{truncated}..."


def classify_signals(title: str, summary: str, source_type: str = "rss") -> list[str]:
    text = f"{title} {summary}"
    signals: list[str] = []
    for sig, pattern in SIGNAL_PATTERNS.items():
        if pattern.search(text):
            signals.append(sig)
    if source_type == "github_release" and "release" not in signals:
        signals.append("release")
    # Preserve priority order
    priority = ["security", "breaking", "release", "ga"]
    return [s for s in priority if s in signals]


def validate_feed_url(url: str) -> str:
    cleaned = url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError("Feed URL must start with http:// or https://")
    hostname = (parsed.hostname or "").lower()
    if not hostname:
        raise ValueError("Feed URL must include a valid hostname")
    if hostname in {"localhost", "localhost.localdomain"} or hostname.endswith(".local"):
        raise ValueError("Local network hostnames are not permitted")
    try:
        ip = ipaddress.ip_address(hostname)
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
        ):
            raise ValueError("Private or loopback IP addresses are not permitted")
    except ValueError as exc:
        if "not permitted" in str(exc):
            raise
    return cleaned


def build_source_url(
    source_type: str, raw_input: str
) -> tuple[str, str | None]:
    """Normalize user input into a valid RSS/Atom feed URL and optional search query."""
    value = raw_input.strip()
    if not value:
        raise ValueError("Source URL, GitHub repo, or search query is required")

    if source_type == "search":
        encoded = quote_plus(value)
        feed_url = (
            f"https://news.google.com/rss/search?q={encoded}&hl=en-US&gl=US&ceid=US:en"
        )
        return feed_url, value

    if source_type == "github_release":
        if value.startswith(("http://", "https://")):
            parsed = urlparse(value)
            if parsed.hostname not in {"github.com", "www.github.com"}:
                raise ValueError("GitHub release source must point to github.com")
            path_parts = [p for p in parsed.path.strip("/").split("/") if p]
            if len(path_parts) < 2:
                raise ValueError("Expected github.com/owner/repo")
            owner, repo = path_parts[0], path_parts[1]
        else:
            parts = [p for p in value.strip("/").split("/") if p]
            if len(parts) != 2:
                raise ValueError("GitHub repository must be formatted as owner/repo")
            owner, repo = parts[0], parts[1]
        if not re.match(r"^[A-Za-z0-9_.-]+$", owner) or not re.match(
            r"^[A-Za-z0-9_.-]+$", repo
        ):
            raise ValueError("Invalid GitHub owner/repo name")
        return f"https://github.com/{owner}/{repo}/releases.atom", None

    # Default: direct RSS / Atom feed URL
    return validate_feed_url(value), None


def _parse_entry_date(entry: Any, fallback_iso: str) -> str:
    for attr in ("published_parsed", "updated_parsed", "created_parsed"):
        struct_time = getattr(entry, attr, None) or entry.get(attr)
        if struct_time:
            try:
                ts = timegm(struct_time)
                dt = datetime.fromtimestamp(ts, tz=timezone.utc)
                return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
            except (TypeError, ValueError, OverflowError):
                continue
    return fallback_iso


def parse_feed_content(
    content: str,
    source_type: str = "rss",
    max_items: int | None = None,
) -> list[dict[str, Any]]:
    """Parse RSS/Atom XML text into normalized item dictionaries."""
    limit = max_items or settings.MAX_ITEMS_PER_SOURCE
    parsed = feedparser.parse(content)
    if parsed.bozo and not parsed.entries:
        raise ValueError(f"Invalid feed XML: {parsed.bozo_exception}")

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    normalized: list[dict[str, Any]] = []

    for entry in parsed.entries[:limit]:
        title = clean_html(entry.get("title", ""), max_length=240)
        link = (entry.get("link") or "").strip()
        if not title or not link:
            continue

        raw_summary = entry.get("summary") or entry.get("description") or ""
        if not raw_summary and entry.get("content"):
            first_content = entry["content"][0]
            raw_summary = first_content.get("value", "") if isinstance(first_content, dict) else ""
        summary = clean_html(raw_summary, max_length=360)

        external_id = (
            entry.get("id")
            or entry.get("guid")
            or hashlib.sha256(f"{link}|{title}".encode("utf-8")).hexdigest()[:32]
        )
        author = clean_html(entry.get("author", ""), max_length=100)
        published_at = _parse_entry_date(entry, now_iso)
        signals = classify_signals(title, summary, source_type=source_type)

        normalized.append(
            {
                "external_id": str(external_id)[:255],
                "title": title,
                "url": link,
                "summary": summary,
                "author": author,
                "published_at": published_at,
                "signals": signals,
            }
        )

    return normalized


async def fetch_feed(
    client: httpx.AsyncClient,
    url: str,
    source_type: str = "rss",
) -> list[dict[str, Any]]:
    """Fetch a single feed over HTTP and parse its entries."""
    response = await client.get(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
        },
        follow_redirects=True,
        timeout=settings.FETCH_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    return parse_feed_content(response.text, source_type=source_type)
