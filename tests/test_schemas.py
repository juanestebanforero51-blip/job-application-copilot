from pathlib import Path

from src.schemas.job import RawJobPosting
from src.schemas.profile import load_master_profile


def test_master_profile_loads_cleanly() -> None:
    profile = load_master_profile(Path("data/perfil_maestro.example.json"))
    assert profile.candidate.full_name == "Tu Nombre"
    assert "Python" in profile.skills.primary
    assert "Azure" in profile.hard_constraints.forbidden_technologies_and_claims


def test_job_dedup_hash_ignores_query_params() -> None:
    j1 = RawJobPosting(
        source="remotive",
        title="Junior Python Developer",
        company="TechCorp",
        url="https://example.com/jobs/123?utm_source=abc",
        description_text="Python FastAPI",
    )
    j2 = RawJobPosting(
        source="remotive",
        title="junior python developer ",
        company="techcorp",
        url="https://example.com/jobs/123/",
        description_text="Python FastAPI",
    )
    assert j1.dedup_hash == j2.dedup_hash
