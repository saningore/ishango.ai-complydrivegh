"""Fetch allowlisted pages and reject anything that is not usable text."""

from __future__ import annotations

from dataclasses import dataclass
from html.parser import HTMLParser

import httpx

from complydrive.knowledge.authority import content_hash, host_allowed, host_of

MIN_CHARS = 400
MAX_BYTES = 1_000_000
REJECT_MARKERS = (
    "access denied",
    "captcha",
    "enable javascript",
    "just a moment",
    "attention required",
)


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in {"script", "style", "noscript"}:
            self._skip += 1
        if tag in {"p", "div", "li", "h1", "h2", "h3", "br", "tr", "section"}:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript"} and self._skip:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if not self._skip and data.strip():
            self.parts.append(data)


def html_to_text(raw: str) -> str:
    parser = _TextExtractor()
    parser.feed(raw)
    parser.close()
    text = " ".join("".join(parser.parts).split())
    return text.strip()


@dataclass
class FetchResult:
    ok: bool
    requested_url: str
    final_url: str
    http_status: int
    text: str
    content_hash: str
    quality_ok: bool
    notes: str


def assess_text(text: str, required_terms: list[str] | None) -> tuple[bool, str]:
    cleaned = " ".join((text or "").split())
    if len(cleaned) < MIN_CHARS:
        return False, f"extracted text is {len(cleaned)} characters; need at least {MIN_CHARS}"
    lowered = cleaned.lower()
    if any(marker in lowered for marker in REJECT_MARKERS) and len(cleaned) < 1500:
        return False, "page looks like a block page rather than an official document"
    terms = [t.lower() for t in (required_terms or []) if t.strip()]
    if terms and not any(term in lowered for term in terms):
        return False, "page text does not contain the expected official terms"
    return True, "quality passed"


def fetch_source(source: dict, *, client: httpx.Client | None = None, timeout: float = 8.0) -> FetchResult:
    """GET one registry URL. The final host must stay on that source's allowlist."""
    url = str(source.get("url") or "")
    allowed = list(source.get("allowed_hosts") or [])
    if not host_allowed(url, allowed):
        return FetchResult(False, url, "", 0, "", "", False, "requested host is not on this source allowlist")

    owns_client = client is None
    http = client or httpx.Client(timeout=timeout, follow_redirects=True)
    try:
        response = http.get(url, headers={"User-Agent": "ComplyDriveGH/knowledge-ingest"})
        final_url = str(response.url)
        if not host_allowed(final_url, allowed):
            return FetchResult(
                False,
                url,
                final_url,
                response.status_code,
                "",
                "",
                False,
                f"redirect left the allowlist ({host_of(final_url)})",
            )
        if response.status_code != 200:
            return FetchResult(
                False,
                url,
                final_url,
                response.status_code,
                "",
                "",
                False,
                f"HTTP {response.status_code}",
            )
        raw = response.text
        if len(raw.encode("utf-8", errors="ignore")) > MAX_BYTES:
            raw = raw[:MAX_BYTES]
        text = html_to_text(raw)[:20000]
        quality_ok, notes = assess_text(text, list(source.get("required_terms") or []))
        digest = content_hash(text) if text else ""
        return FetchResult(
            quality_ok,
            url,
            final_url,
            response.status_code,
            text if quality_ok else "",
            digest if quality_ok else "",
            quality_ok,
            notes,
        )
    except httpx.HTTPError as exc:
        return FetchResult(False, url, "", 0, "", "", False, f"fetch failed: {exc.__class__.__name__}")
    finally:
        if owns_client:
            http.close()
