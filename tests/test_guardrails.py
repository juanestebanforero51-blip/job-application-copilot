from pathlib import Path

from src.agents.cv_tailor import build_deterministic_fallback_plan, validate_cv_plan
from src.agents.evaluator import apply_deterministic_overrides
from src.schemas.evaluation import CVTailoringHints, JobEvaluationResult, MissingKeyword
from src.schemas.profile import load_master_profile


def test_fallback_plan_passes_guardrail() -> None:
    profile = load_master_profile(Path("data/perfil_maestro.example.json"))
    plan = build_deterministic_fallback_plan(profile, track_id="track_ai_automation", language="en")
    assert validate_cv_plan(plan, profile) == []


def test_guardrail_blocks_azure_and_unverified_skills() -> None:
    profile = load_master_profile(Path("data/perfil_maestro.example.json"))
    plan = build_deterministic_fallback_plan(profile, track_id="track_junior_data", language="es")

    tampered = plan.model_copy(
        update={
            "headline": "Ingeniero de Datos y Microsoft Azure Administrator",
            "highlighted_skills": ["Python", "Kubernetes", "Snowflake"],
        }
    )
    violations = validate_cv_plan(tampered, profile)
    assert any("Azure" in v for v in violations)
    assert any("Snowflake" in v for v in violations)
    assert any("Kubernetes" in v for v in violations)


def test_evaluator_override_forces_discard_on_blocker_or_non_colombia() -> None:
    profile = load_master_profile(Path("data/perfil_maestro.example.json"))
    raw = JobEvaluationResult(
        fit_score=9,
        decision="GENERAR_CV",
        role_track_match="track_ai_automation",
        detected_language="en",
        remote_compatible_colombia=False,
        seniority_fit="ideal_junior_entry",
        decision_rationale="Strong Python match but restricted to US residents.",
        matched_evidence=[],
        missing_keywords=[
            MissingKeyword(keyword="Azure", severity="blocker", is_forbidden_claim=False)
        ],
        red_flags=[],
        cv_tailoring_hints=CVTailoringHints(
            recommended_cv_language="en",
            priority_experience_ids=["exp_rlhf_2026"],
            priority_project_ids=["proj_multi_agent_retention"],
            safe_keywords_to_highlight=["Python", "Azure"],
        ),
    )
    fixed = apply_deterministic_overrides(raw, profile)
    assert fixed.decision == "DESCARTAR"
    assert fixed.cv_tailoring_hints is None
    assert fixed.missing_keywords[0].is_forbidden_claim is True
