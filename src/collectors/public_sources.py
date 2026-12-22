from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import Any

import feedparser
import httpx

from src.schemas.job import RawJobPosting

HTML_TAG_RE = re.compile(r"<[^>]+>")
WHITESPACE_RE = re.compile(r"\s+")


def clean_html(raw_html: str) -> str:
    text = HTML_TAG_RE.sub(" ", raw_html or "")
    text = html.unescape(text)
    return WHITESPACE_RE.sub(" ", text).strip()


class PreFilter:
    def __init__(self, rules_path: Path) -> None:
        rules = json.loads(rules_path.read_text(encoding="utf-8"))
        self.must_match_title: list[str] = [
            k.lower() for k in rules.get("must_match_title_any", [])
        ]
        self.must_match: list[str] = [k.lower() for k in rules["must_match_any_keyword"]]
        self.exclude_title: list[str] = [k.lower() for k in rules["exclude_title_keywords"]]
        self.exclude_location: list[str] = [k.lower() for k in rules["exclude_location_keywords"]]

    def check(self, job: RawJobPosting) -> tuple[bool, str | None]:
        title_l = job.title.lower()
        location_l = f"{job.location_raw.lower()} {title_l}"
        haystack = f"{title_l} {job.description_text[:2500].lower()} {' '.join(job.tags).lower()}"

        for bad_loc in self.exclude_location:
            if bad_loc in location_l:
                return False, f"location_excluded:{bad_loc}"

        for bad_title in self.exclude_title:
            pattern = re.compile(rf"(?<!\w){re.escape(bad_title)}(?!\w)", re.IGNORECASE)
            if pattern.search(title_l):
                return False, f"title_excluded:{bad_title}"

        if self.must_match_title and not any(
            re.search(rf"(?<!\w){re.escape(kw)}(?!\w)", title_l) for kw in self.must_match_title
        ):
            return False, "title_not_target_role"

        if not any(kw in haystack for kw in self.must_match):
            return False, "no_target_stack_keyword"

        return True, None


def fetch_remotive(client: httpx.Client, limit: int = 50) -> list[RawJobPosting]:
    jobs: list[RawJobPosting] = []
    endpoints = [
        f"https://remotive.com/api/remote-jobs?category=software-dev&limit={limit}",
        f"https://remotive.com/api/remote-jobs?category=data&limit={limit}",
    ]
    for url in endpoints:
        try:
            resp = client.get(url, timeout=20.0)
            resp.raise_for_status()
            payload: dict[str, Any] = resp.json()
            for item in payload.get("jobs", []):
                jobs.append(
                    RawJobPosting(
                        source="remotive",
                        external_id=str(item.get("id", "")),
                        title=item.get("title", "").strip(),
                        company=item.get("company_name", "Unknown").strip(),
                        url=item.get("url", "").strip(),
                        location_raw=item.get("candidate_required_location") or "Worldwide",
                        salary_raw=item.get("salary") or "",
                        published_at=item.get("publication_date") or "",
                        tags=item.get("tags") or [],
                        description_text=clean_html(item.get("description", ""))[:8000],
                    )
                )
        except Exception as exc:
            print(f"[WARN] Remotive error ({url}): {exc}")
    return jobs


def fetch_jobicy(client: httpx.Client, count: int = 50) -> list[RawJobPosting]:
    jobs: list[RawJobPosting] = []
    url = f"https://jobicy.com/api/v2/remote-jobs?count={count}"
    try:
        resp = client.get(url, timeout=20.0)
        resp.raise_for_status()
        payload: dict[str, Any] = resp.json()
        for item in payload.get("jobs", []):
            jobs.append(
                RawJobPosting(
                    source="jobicy",
                    external_id=str(item.get("id", "")),
                    title=html.unescape(item.get("jobTitle", "")).strip(),
                    company=html.unescape(item.get("companyName", "Unknown")).strip(),
                    url=item.get("url", "").strip(),
                    location_raw=item.get("jobGeo") or "Anywhere",
                    salary_raw="",
                    published_at=item.get("pubDate") or "",
                    tags=item.get("jobIndustry") or [],
                    description_text=clean_html(
                        item.get("jobDescription") or item.get("jobExcerpt") or ""
                    )[:8000],
                )
            )
    except Exception as exc:
        print(f"[WARN] Jobicy error: {exc}")
    return jobs


def fetch_weworkremotely_rss(client: httpx.Client) -> list[RawJobPosting]:
    jobs: list[RawJobPosting] = []
    feeds = [
        "https://weworkremotely.com/categories/remote-back-end-programming-jobs.rss",
        "https://weworkremotely.com/categories/remote-programming-jobs.rss",
    ]
    for feed_url in feeds:
        try:
            resp = client.get(feed_url, timeout=20.0)
            resp.raise_for_status()
            parsed = feedparser.parse(resp.text)
            for entry in parsed.entries:
                raw_title = entry.get("title", "").strip()
                if ":" in raw_title:
                    company, title = [part.strip() for part in raw_title.split(":", 1)]
                else:
                    company, title = "Unknown", raw_title
                jobs.append(
                    RawJobPosting(
                        source="wwr_rss",
                        external_id=entry.get("id", entry.get("link", "")),
                        title=title,
                        company=company,
                        url=entry.get("link", "").strip(),
                        location_raw=entry.get("region", "Remote"),
                        published_at=entry.get("published", ""),
                        description_text=clean_html(entry.get("summary", ""))[:8000],
                    )
                )
        except Exception as exc:
            print(f"[WARN] WWR RSS error ({feed_url}): {exc}")
    return jobs


def collect_all_public_jobs() -> list[RawJobPosting]:
    headers = {"User-Agent": "JobApplicationCopilot/0.1 (personal-job-search)"}
    with httpx.Client(headers=headers, follow_redirects=True) as client:
        results: list[RawJobPosting] = []
        results.extend(fetch_remotive(client))
        results.extend(fetch_jobicy(client))
        results.extend(fetch_weworkremotely_rss(client))
    return results
