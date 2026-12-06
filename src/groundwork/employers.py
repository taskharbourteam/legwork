"""Recognise employer careers pages and return their JSON feed URLs.

This module lets a person watch employers' own careers sites (not just job boards).
Postings on the five big applicant-tracking systems have public JSON feeds that the
Groundwork Chrome extension reads; this module recognises a careers-page URL and
works out the feed.
"""

from __future__ import annotations

import re
import urllib.parse
from typing import Pattern

WATCH_BOARDS = ("greenhouse", "lever", "ashby", "smartrecruiters", "workday")
WATCH_MAX_AGE_HOURS = 24 * 45
LABELS = {
    "greenhouse": "Greenhouse",
    "lever": "Lever",
    "ashby": "Ashby",
    "smartrecruiters": "SmartRecruiters",
    "workday": "Workday",
}

_PATTERNS: list[tuple[str, Pattern[str]]] = [
    (
        "greenhouse",
        re.compile(
            r"^(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io/(?:embed/job_board\?for=)?(?P<co>[A-Za-z0-9_-]+)",
            re.IGNORECASE,
        ),
    ),
    (
        "lever",
        re.compile(
            r"^jobs\.(?:eu\.)?lever\.co/(?P<co>[A-Za-z0-9._-]+)", re.IGNORECASE
        ),
    ),
    (
        "ashby",
        re.compile(r"^jobs\.ashbyhq\.com/(?P<co>[^/?#]+)", re.IGNORECASE),
    ),
    (
        "smartrecruiters",
        re.compile(
            r"^(?:jobs|careers)\.smartrecruiters\.com/(?P<co>[A-Za-z0-9_-]+)",
            re.IGNORECASE,
        ),
    ),
    (
        "workday",
        re.compile(
            r"^(?P<tenant>[A-Za-z0-9_-]+)\.(?P<wd>wd\d+)\.myworkdayjobs\.com/(?:[a-z]{2}-[A-Z]{2}/)?(?P<site>[A-Za-z0-9_-]+)",
            re.IGNORECASE,
        ),
    ),
]


def normalize_employer(url: str) -> tuple[str, str, str] | None:
    """Normalise an employer careers URL to a canonical form.

    Args:
        url: The URL to normalise, with or without scheme.

    Returns:
        A tuple of (board, canonical_url, company) if the URL matches one of the
        known patterns, otherwise None.
    """
    url = url.strip()
    if url.startswith("http://"):
        url = url[7:]
    elif url.startswith("https://"):
        url = url[8:]
    for board, pattern in _PATTERNS:
        match = pattern.search(url)
        if match:
            groups = match.groupdict()
            if board == "greenhouse":
                co = groups["co"]
                canonical = f"https://job-boards.greenhouse.io/{co}"
                company = co.replace("-", " ").replace("_", " ").title()
                return (board, canonical, company)
            elif board == "lever":
                co = groups["co"]
                canonical = f"https://jobs.lever.co/{co}"
                company = co.replace("-", " ").replace("_", " ").title()
                return (board, canonical, company)
            elif board == "ashby":
                co = groups["co"]
                canonical = f"https://jobs.ashbyhq.com/{co}"
                company = urllib.parse.unquote(co).replace("-", " ").replace("_", " ").replace("%20", " ").title()
                return (board, canonical, company)
            elif board == "smartrecruiters":
                co = groups["co"]
                canonical = f"https://jobs.smartrecruiters.com/{co}"
                company = co.replace("-", " ").replace("_", " ").title()
                return (board, canonical, company)
            elif board == "workday":
                tenant = groups["tenant"]
                wd = groups["wd"]
                site = groups["site"]
                canonical = f"https://{tenant}.{wd}.myworkdayjobs.com/{site}"
                company = tenant.replace("-", " ").replace("_", " ").title()
                return (board, canonical, company)
    return None


def feed_url(board: str, url: str) -> str:
    """Return the JSON feed URL for a given board and canonical URL.

    Args:
        board: The board name (one of WATCH_BOARDS).
        url: The canonical URL returned by normalize_employer.

    Returns:
        The JSON feed URL.

    Raises:
        ValueError: If the board or URL is unknown.
    """
    if board not in WATCH_BOARDS:
        raise ValueError(f"Unknown board: {board}")
    if board == "greenhouse":
        co = url.split("/")[-1]
        return f"https://boards-api.greenhouse.io/v1/boards/{co}/jobs?content=true"
    elif board == "lever":
        co = url.split("/")[-1]
        return f"https://api.lever.co/v0/postings/{co}?mode=json"
    elif board == "ashby":
        co = url.split("/")[-1]
        return f"https://api.ashbyhq.com/posting-api/job-board/{co}?includeCompensation=true"
    elif board == "smartrecruiters":
        co = url.split("/")[-1]
        return f"https://api.smartrecruiters.com/v1/companies/{co}/postings?limit=100"
    elif board == "workday":
        u = urllib.parse.urlparse(url)
        tenant, wd = u.netloc.split(".")[:2]
        site = u.path.strip("/").split("/")[0]
        if not site:
            raise ValueError(f"Unknown URL: {url}")
        return f"https://{tenant}.{wd}.myworkdayjobs.com/wday/cxs/{tenant}/{site}/jobs"
    raise ValueError(f"Unknown URL: {url}")


def is_watch(board: str) -> bool:
    """Check if a board is one of the watched boards."""
    return board in WATCH_BOARDS
