"""What ComplyDrive is allowed to cite.

A page is citable only when all of these are true:

- the host is on the official allowlist
- the text was fetched live (a hand-written fixture never qualifies)
- a quality check passed
- a person approved that exact text
- the stored hash still matches the text
- the extract is inside its freshness window
"""

from __future__ import annotations

import hashlib
import re
from datetime import date, datetime
from urllib.parse import urlparse

OFFICIAL_HOSTS = frozenset(
    {
        "dvla.gov.gh",
        "www.dvla.gov.gh",
        "nrsa.gov.gh",
        "www.nrsa.gov.gh",
        "nicgh.org",
        "www.nicgh.org",
        "police.gov.gh",
        "www.police.gov.gh",
        "gra.gov.gh",
        "www.gra.gov.gh",
        "mot.gov.gh",
        "www.mot.gov.gh",
        "bcp.gov.gh",
        "www.bcp.gov.gh",
        "parliament.gh",
        "www.parliament.gh",
    }
)

NEWS_HOSTS = frozenset(
    {
        "graphic.com.gh",
        "www.graphic.com.gh",
        "myjoyonline.com",
        "www.myjoyonline.com",
    }
)

AMOUNT_RE = re.compile(r"(?:GH₵|GHS|GHC)\s*[\d,]+(?:\.\d+)?", re.IGNORECASE)


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def host_of(url: str) -> str:
    return (urlparse(url).hostname or "").lower()


def host_allowed(url: str, allowed_hosts: list[str] | tuple[str, ...] | None = None) -> bool:
    host = host_of(url)
    if not host:
        return False
    allowed = {h.lower() for h in (allowed_hosts or [])}
    if allowed:
        return host in allowed
    return host in OFFICIAL_HOSTS or host in NEWS_HOSTS


def amounts_in(text: str) -> set[str]:
    found = set()
    for match in AMOUNT_RE.findall(text or ""):
        compact = re.sub(r"\s+", "", match).upper().replace("GHC", "GHS").replace("GH₵", "GHS")
        found.add(compact)
    return found


def _as_date(value: datetime | date | None) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    return value


def citation_block(doc, today: date | None = None) -> tuple[bool, str]:
    """Return whether this row may be quoted as an official source, and why not."""
    today = today or date.today()
    authority = getattr(doc, "authority", "fixture") or "fixture"
    if authority != "official":
        return False, f"authority is {authority}; only live official pages can be cited"
    if getattr(doc, "fetch_status", "") != "live":
        return False, "text was not fetched live from the official host"
    if getattr(doc, "status", "") != "approved":
        return False, f"review status is {getattr(doc, 'status', '')}"
    if not getattr(doc, "quality_ok", False):
        return False, "quality check did not pass"
    if not host_allowed(getattr(doc, "source_url", ""), None) or host_of(doc.source_url) not in OFFICIAL_HOSTS:
        return False, "source host is not on the official allowlist"
    body = getattr(doc, "body", "") or ""
    digest = getattr(doc, "content_hash", "") or ""
    if not digest or digest != content_hash(body):
        return False, "stored text does not match its integrity hash"
    if not getattr(doc, "reviewed_by", None):
        return False, "no reviewer is recorded"
    fetched = _as_date(getattr(doc, "fetched_at", None)) or _as_date(getattr(doc, "reviewed_at", None))
    window = int(getattr(doc, "stale_after_days", 180) or 180)
    if fetched is None or (today - fetched).days > window:
        return False, f"extract is older than {window} days and must be fetched and reviewed again"
    return True, "citable"
