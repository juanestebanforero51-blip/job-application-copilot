from pathlib import Path

from src.collectors.public_sources import PreFilter
from src.schemas.job import RawJobPosting


def test_prefilter_accepts_junior_python_remote() -> None:
    pf = PreFilter(Path("data/rules_filter.json"))
    job = RawJobPosting(
        source="remotive",
        title="Junior Python & n8n Automation Engineer",
        company="Acme Remote",
        url="https://example.com/jobs/1",
        location_raw="Worldwide",
        description_text="Build FastAPI webhooks and ETL pipelines with Python and Pandas.",
    )
    passed, reason = pf.check(job)
    assert passed is True
    assert reason is None


def test_prefilter_rejects_senior_or_us_only() -> None:
    pf = PreFilter(Path("data/rules_filter.json"))
    senior_job = RawJobPosting(
        source="remotive",
        title="Senior Staff Python Engineer",
        company="BigCorp",
        url="https://example.com/jobs/2",
        location_raw="Worldwide",
        description_text="Python FastAPI",
    )
    passed, reason = pf.check(senior_job)
    assert passed is False
    assert reason and reason.startswith("title_excluded:")

    us_only_job = RawJobPosting(
        source="jobicy",
        title="Junior Data Analyst",
        company="USCo",
        url="https://example.com/jobs/3",
        location_raw="USA Only",
        description_text="SQL and Python",
    )
    passed2, reason2 = pf.check(us_only_job)
    assert passed2 is False
    assert reason2 and reason2.startswith("location_excluded:")
