from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field

# Nota de arquitectura: se omite ConfigDict(extra="forbid") en los modelos enviados
# directamente como response_schema a Gemini porque algunos endpoints rechazan
# `additionalProperties: false` en OpenAPI. La validación de tipos/enums/rangos
# sigue siendo estricta al hidratar con Pydantic v2.


class MatchedEvidence(BaseModel):
    job_requirement: str
    profile_evidence_id: str
    match_strength: Literal["strong", "partial"]


class MissingKeyword(BaseModel):
    keyword: str
    severity: Literal["blocker", "important", "nice_to_have"]
    is_forbidden_claim: bool


class CVTailoringHints(BaseModel):
    recommended_cv_language: Literal["es", "en"]
    priority_experience_ids: list[str]
    priority_project_ids: list[str]
    safe_keywords_to_highlight: list[str]


class JobEvaluationResult(BaseModel):
    fit_score: int = Field(ge=1, le=10)
    decision: Literal["GENERAR_CV", "REVISAR_MANUAL", "DESCARTAR"]
    role_track_match: Literal[
        "track_ai_automation",
        "track_junior_data",
        "track_junior_python_backend",
        "out_of_scope",
    ]
    detected_language: Literal["es", "en", "other"]
    remote_compatible_colombia: bool
    seniority_fit: Literal["ideal_junior_entry", "stretch_mid_viable", "too_senior_reject"]
    decision_rationale: str = Field(min_length=20, max_length=1500)
    matched_evidence: list[MatchedEvidence]
    missing_keywords: list[MissingKeyword]
    red_flags: list[str]
    cv_tailoring_hints: CVTailoringHints | None = None
