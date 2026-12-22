from __future__ import annotations

import json
import re
from typing import Any

from src.agents.gemini_client import StructuredGeminiClient
from src.schemas.cv_plan import TailoredBullet, TailoredCVPlan, TailoredSectionEntry
from src.schemas.evaluation import JobEvaluationResult
from src.schemas.profile import MasterProfile

TAILOR_SYSTEM_PROMPT = """
Eres un editor experto en CVs técnicos compatibles con ATS (Applicant Tracking Systems).
Tu misión es adaptar el CV del candidato a una vacante específica usando EXCLUSIVAMENTE hechos
verificables de perfil_maestro.json.

REGLAS ANTI-ALUCINACIÓN (VIOLARLAS INVALIDA LA SALIDA):
1. Usa SOLO los source_id y source_bullet_id exactos que existen en perfil_maestro.json.
2. Puedes reordenar experiencias, proyectos y viñetas, y ajustar verbos de acción o terminología
   equivalente, PERO NUNCA inventar métricas (%, $, usuarios), empresas, fechas ni tecnologías
   que no figuren en perfil_maestro.json.
3. En highlighted_skills incluye ÚNICAMENTE strings que existan textualmente en
   skills.primary, skills.secondary o skills.tools_and_platforms de perfil_maestro.json.
4. PROHIBIDO mencionar cualquier término listado en hard_constraints.forbidden_technologies_and_claims.
5. Respeta el idioma solicitado ('es' o 'en') en headline, professional_summary y todas las viñetas.
"""


class GuardrailViolationError(ValueError):
    def __init__(self, violations: list[str]) -> None:
        self.violations = violations
        super().__init__("Violaciones de guardrail anti-alucinación: " + "; ".join(violations))


def validate_cv_plan(plan: TailoredCVPlan, profile: MasterProfile) -> list[str]:
    """Verifica deterministamente que el plan de CV no invente IDs, skills ni claims prohibidos."""
    violations: list[str] = []

    exp_map = profile.experience_by_id()
    proj_map = profile.projects_by_id()
    verified_skills = profile.skills.all_verified_skills

    # 1. Validar skills resaltadas contra lista verificada
    for skill in plan.highlighted_skills:
        if skill.strip().lower() not in verified_skills:
            violations.append(f"Skill no verificada en perfil_maestro.json: '{skill}'")

    # 2. Validar IDs de experiencia y pertenencia de bullets
    for entry in plan.experience_entries:
        if entry.source_id not in exp_map:
            violations.append(f"ID de experiencia inexistente: '{entry.source_id}'")
            continue
        valid_bullets = {b.id for b in exp_map[entry.source_id].bullets}
        for b in entry.bullets:
            if b.source_bullet_id not in valid_bullets:
                violations.append(
                    f"Bullet '{b.source_bullet_id}' no pertenece a '{entry.source_id}'"
                )

    # 3. Validar IDs de proyectos y pertenencia de bullets
    for entry in plan.project_entries:
        if entry.source_id not in proj_map:
            violations.append(f"ID de proyecto inexistente: '{entry.source_id}'")
            continue
        valid_bullets = {b.id for b in proj_map[entry.source_id].bullets}
        for b in entry.bullets:
            if b.source_bullet_id not in valid_bullets:
                violations.append(
                    f"Bullet '{b.source_bullet_id}' no pertenece a '{entry.source_id}'"
                )

    # 4. Escanear todo el texto generado contra términos prohibidos (ej. Azure)
    all_texts = [
        plan.headline,
        plan.professional_summary,
        *plan.highlighted_skills,
        *(b.tailored_text for e in plan.experience_entries for b in e.bullets),
        *(b.tailored_text for p in plan.project_entries for b in p.bullets),
    ]
    joined = "\n".join(all_texts)

    for forbidden in profile.hard_constraints.forbidden_technologies_and_claims:
        pattern = re.compile(rf"(?<!\w){re.escape(forbidden)}(?!\w)", re.IGNORECASE)
        if pattern.search(joined):
            violations.append(f"Término prohibido detectado en el CV: '{forbidden}'")

    return violations


def build_deterministic_fallback_plan(
    profile: MasterProfile,
    track_id: str = "track_ai_automation",
    language: str = "en",
) -> TailoredCVPlan:
    """Construye un plan de CV 100% libre de LLM directamente desde perfil_maestro.json."""
    lang = "es" if language == "es" else "en"
    tp = profile.target_profile_by_id(track_id)

    headline = tp.title_es if lang == "es" else tp.title_en
    summary = tp.summary_es if lang == "es" else tp.summary_en

    exp_entries = [
        TailoredSectionEntry(
            source_id=exp.id,
            bullets=[
                TailoredBullet(
                    source_bullet_id=b.id,
                    tailored_text=b.text_es if lang == "es" else b.text_en,
                )
                for b in exp.bullets
            ],
        )
        for exp in profile.experience
    ]

    proj_entries = [
        TailoredSectionEntry(
            source_id=proj.id,
            bullets=[
                TailoredBullet(
                    source_bullet_id=b.id,
                    tailored_text=b.text_es if lang == "es" else b.text_en,
                )
                for b in proj.bullets
            ],
        )
        for proj in profile.projects
    ]

    highlighted = list(profile.skills.primary[:12])
    plan = TailoredCVPlan(
        language=lang,
        headline=headline,
        professional_summary=summary,
        highlighted_skills=highlighted,
        experience_entries=exp_entries,
        project_entries=proj_entries,
    )
    violations = validate_cv_plan(plan, profile)
    if violations:
        raise GuardrailViolationError(violations)
    return plan


class CVTailorAgent:
    def __init__(self, gemini: StructuredGeminiClient, profile: MasterProfile) -> None:
        self.gemini = gemini
        self.profile = profile

    def tailor(
        self,
        job_row: dict[str, Any],
        evaluation: JobEvaluationResult,
    ) -> TailoredCVPlan:
        target_lang = (
            evaluation.cv_tailoring_hints.recommended_cv_language
            if evaluation.cv_tailoring_hints
            else ("es" if evaluation.detected_language == "es" else "en")
        )
        hints_json = (
            evaluation.cv_tailoring_hints.model_dump()
            if evaluation.cv_tailoring_hints
            else {}
        )

        base_prompt = (
            f"IDIOMA REQUERIDO PARA EL CV: {target_lang}\n"
            f"TRACK OBJETIVO DETECTADO: {evaluation.role_track_match}\n"
            f"HINTS DE PRIORIZACIÓN: {json.dumps(hints_json, ensure_ascii=False)}\n\n"
            "=== PERFIL MAESTRO VERIFICADO ===\n"
            f"{json.dumps(self.profile.model_dump(), ensure_ascii=False)}\n\n"
            "=== VACANTE OBJETIVO ===\n"
            f"Título: {job_row['title']}\n"
            f"Empresa: {job_row['company']}\n"
            f"Descripción:\n{job_row['description_text'][:5000]}"
        )

        prompt = base_prompt
        for attempt in range(1, 3):
            plan = self.gemini.generate_structured(
                system_instruction=TAILOR_SYSTEM_PROMPT,
                user_prompt=prompt,
                response_model=TailoredCVPlan,
                temperature=0.15,
            )
            violations = validate_cv_plan(plan, self.profile)
            if not violations:
                return plan
            print(
                f"[WARN] Guardrail rechazó el plan de CV (intento {attempt}/2): {violations}"
            )
            prompt = (
                base_prompt
                + "\n\n=== CORRECCIÓN OBLIGATORIA ===\n"
                + "Tu respuesta anterior fue rechazada por estas violaciones:\n- "
                + "\n- ".join(violations)
                + "\nCorrígelo sin inventar nada fuera de perfil_maestro.json."
            )

        print(
            "[WARN] Usando plan determinista de respaldo (100% libre de alucinaciones)."
        )
        return build_deterministic_fallback_plan(
            self.profile,
            track_id=evaluation.role_track_match,
            language=target_lang,
        )
