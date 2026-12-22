from __future__ import annotations

from datetime import date
import json
from typing import Any

from src.agents.gemini_client import StructuredGeminiClient
from src.schemas.evaluation import JobEvaluationResult
from src.schemas.profile import MasterProfile

EVALUATOR_SYSTEM_PROMPT = """
Eres un evaluador técnico estricto de vacantes remotas.
Tu trabajo es comparar UNA vacante contra el archivo perfil_maestro.json del candidato y emitir
una evaluación objetiva, conservadora y 100% honesta en JSON estructurado.

REGLAS CRÍTICAS:
1. NUNCA asumas que el candidato domina tecnologías ausentes en perfil_maestro.json.
2. Si la vacante exige administración de Microsoft Azure, DevOps senior, Kubernetes en producción,
   residencia obligatoria fuera de Colombia/LATAM o +4 años obligatorios de ingeniería senior,
   marca los bloqueadores en missing_keywords (severity='blocker') y en red_flags.
3. En matched_evidence, cita SIEMPRE IDs reales de perfil_maestro.json
   (ej: exp_rlhf_b1, exp_free_b2, proj_sdl_b1, proj_mar_b2, skills.primary).
4. En cv_tailoring_hints.safe_keywords_to_highlight SOLO puedes incluir skills que YA existan
   en perfil_maestro.json. Si decision == 'DESCARTAR', devuelve cv_tailoring_hints como null.
5. Si la vacante está redactada en inglés, recommended_cv_language debe ser 'en'; si está en español, 'es'.
"""


def apply_deterministic_overrides(
    evaluation: JobEvaluationResult,
    profile: MasterProfile,
    min_score_for_cv: int = 7,
) -> JobEvaluationResult:
    """Guardrail determinista post-LLM para proteger contra falsos positivos y alucinaciones."""
    forbidden_lower = {
        term.strip().lower()
        for term in profile.hard_constraints.forbidden_technologies_and_claims
    }
    valid_exp_ids = set(profile.experience_by_id().keys())
    valid_proj_ids = set(profile.projects_by_id().keys())
    verified_terms = profile.all_verified_terms()

    has_blocker = any(mk.severity == "blocker" for mk in evaluation.missing_keywords)

    # Forzar is_forbidden_claim si el LLM lo pasó por alto
    updated_missing = []
    for mk in evaluation.missing_keywords:
        kw_l = mk.keyword.strip().lower()
        is_forb = mk.is_forbidden_claim or any(f in kw_l or kw_l in f for f in forbidden_lower)
        updated_missing.append(mk.model_copy(update={"is_forbidden_claim": is_forb}))

    decision = evaluation.decision
    red_flags = list(evaluation.red_flags)

    if not evaluation.remote_compatible_colombia:
        decision = "DESCARTAR"
        if "Ubicación incompatible con trabajo remoto desde Colombia" not in red_flags:
            red_flags.append("Ubicación incompatible con trabajo remoto desde Colombia")

    if evaluation.seniority_fit == "too_senior_reject" or has_blocker:
        decision = "DESCARTAR"

    if evaluation.role_track_match == "out_of_scope":
        decision = "DESCARTAR"

    if decision == "GENERAR_CV" and evaluation.fit_score < min_score_for_cv:
        decision = "REVISAR_MANUAL" if evaluation.fit_score == min_score_for_cv - 1 else "DESCARTAR"

    hints = evaluation.cv_tailoring_hints
    if decision == "DESCARTAR":
        hints = None
    elif hints is not None:
        safe_exp = [eid for eid in hints.priority_experience_ids if eid in valid_exp_ids]
        safe_proj = [pid for pid in hints.priority_project_ids if pid in valid_proj_ids]
        safe_kws = [
            kw
            for kw in hints.safe_keywords_to_highlight
            if kw.strip().lower() in verified_terms
            and not any(f in kw.strip().lower() for f in forbidden_lower)
        ]
        hints = hints.model_copy(
            update={
                "priority_experience_ids": safe_exp or list(valid_exp_ids),
                "priority_project_ids": safe_proj or list(valid_proj_ids),
                "safe_keywords_to_highlight": safe_kws,
            }
        )

    return evaluation.model_copy(
        update={
            "decision": decision,
            "missing_keywords": updated_missing,
            "red_flags": red_flags,
            "cv_tailoring_hints": hints,
        }
    )


class JobEvaluatorAgent:
    def __init__(
        self,
        gemini: StructuredGeminiClient,
        profile: MasterProfile,
        min_score_for_cv: int = 7,
    ) -> None:
        self.gemini = gemini
        self.profile = profile
        self.min_score_for_cv = min_score_for_cv

    def evaluate(self, job_row: dict[str, Any]) -> JobEvaluationResult:
        today_str = date.today().isoformat()
        prompt = (
            f"=== FECHA ACTUAL DEL SISTEMA: {today_str} ===\n"
            "(Usa esta fecha real para calcular antigüedad; cualquier fecha anterior o igual a hoy es experiencia real y vigente.)\n\n"
            "=== PERFIL MAESTRO VERIFICADO (FUENTE ÚNICA DE VERDAD) ===\n"
            f"{json.dumps(self.profile.model_dump(), ensure_ascii=False)}\n\n"
            "=== VACANTE A EVALUAR ===\n"
            f"Título: {job_row['title']}\n"
            f"Empresa: {job_row['company']}\n"
            f"Ubicación reportada: {job_row.get('location_raw', 'Remote')}\n"
            f"Salario reportado: {job_row.get('salary_raw', 'No especificado')}\n"
            f"URL: {job_row['url']}\n"
            f"Descripción:\n{job_row['description_text'][:6500]}"
        )
        raw_eval = self.gemini.generate_structured(
            system_instruction=EVALUATOR_SYSTEM_PROMPT,
            user_prompt=prompt,
            response_model=JobEvaluationResult,
            temperature=0.1,
        )
        return apply_deterministic_overrides(
            raw_eval,
            self.profile,
            min_score_for_cv=self.min_score_for_cv,
        )
