from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape
from playwright.sync_api import sync_playwright

from src.schemas.cv_plan import TailoredCVPlan
from src.schemas.profile import MasterProfile

SLUG_RE = re.compile(r"[^a-zA-Z0-9]+")

LABELS = {
    "es": {
        "remote_ready": "100% Remoto Tiempo Completo",
        "summary": "Perfil Profesional",
        "skills": "Habilidades Técnicas",
        "core_stack": "Stack Principal",
        "secondary_stack": "Secundario / Ecosistema",
        "experience": "Experiencia",
        "projects": "Proyectos Verificables",
        "education": "Formación",
        "languages": "Idiomas",
    },
    "en": {
        "remote_ready": "100% Full-Time Remote",
        "summary": "Professional Summary",
        "skills": "Technical Skills",
        "core_stack": "Core Stack",
        "secondary_stack": "Additional Technologies",
        "experience": "Experience",
        "projects": "Selected Projects",
        "education": "Education",
        "languages": "Languages",
    },
}


def _slugify(text: str, max_len: int = 32) -> str:
    slug = SLUG_RE.sub("_", text.strip()).strip("_")
    return slug[:max_len] or "item"


def render_cv_html(
    profile: MasterProfile,
    plan: TailoredCVPlan,
    templates_dir: Path = Path("templates"),
) -> str:
    env = Environment(
        loader=FileSystemLoader(str(templates_dir)),
        autoescape=select_autoescape(["html", "xml"]),
    )
    template = env.get_template("cv_ats.html")
    css_content = (templates_dir / "cv_ats.css").read_text(encoding="utf-8")

    exp_map = profile.experience_by_id()
    proj_map = profile.projects_by_id()
    lang = plan.language

    rendered_experience: list[dict[str, Any]] = []
    for entry in plan.experience_entries:
        src_exp = exp_map[entry.source_id]
        rendered_experience.append(
            {
                "role": src_exp.role,
                "company": src_exp.company,
                "employment_type": src_exp.employment_type,
                "start_date": src_exp.start_date,
                "end_date": src_exp.end_date,
                "technologies": src_exp.technologies,
                "bullets": [b.tailored_text for b in entry.bullets],
            }
        )

    rendered_projects: list[dict[str, Any]] = []
    for entry in plan.project_entries:
        src_proj = proj_map[entry.source_id]
        rendered_projects.append(
            {
                "name": src_proj.name,
                "technologies": src_proj.technologies,
                "bullets": [b.tailored_text for b in entry.bullets],
            }
        )

    rendered_education = []
    for edu in profile.education:
        date_label = (
            f"{edu.start_date} – {edu.end_date}"
            if edu.start_date and edu.end_date
            else (edu.year or "")
        )
        rendered_education.append(
            {
                "program": (edu.program_en or edu.program) if lang == "en" else edu.program,
                "institution": edu.institution,
                "date_label": date_label,
                "status_text": edu.status_en if lang == "en" else edu.status,
            }
        )

    rendered_languages = [
        {
            "language": item.language,
            "level": (item.level_en or item.level) if lang == "en" else item.level,
        }
        for item in profile.candidate.languages
    ]

    highlighted_lower = {s.lower() for s in plan.highlighted_skills}
    secondary_skills = [
        s for s in profile.skills.secondary if s.lower() not in highlighted_lower
    ]

    return template.render(
        lang=lang,
        css_content=css_content,
        candidate=profile.candidate,
        plan=plan,
        labels=LABELS[lang],
        secondary_skills=secondary_skills,
        rendered_experience=rendered_experience,
        rendered_projects=rendered_projects,
        rendered_education=rendered_education,
        rendered_languages=rendered_languages,
    )


def build_cv_pdf(
    profile: MasterProfile,
    plan: TailoredCVPlan,
    company: str,
    role_title: str,
    output_dir: Path,
    templates_dir: Path = Path("templates"),
) -> Path:
    """Renderiza HTML local -> PDF usando Playwright Chromium 100% offline (sin navegar a la web)."""
    output_dir.mkdir(parents=True, exist_ok=True)
    date_prefix = datetime.now().strftime("%Y-%m-%d")
    filename = f"{date_prefix}_{_slugify(company)}_{_slugify(role_title)}_{plan.language}.pdf"
    pdf_path = output_dir / filename

    html_content = render_cv_html(profile, plan, templates_dir=templates_dir)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.set_content(html_content, wait_until="load")
            page.pdf(
                path=str(pdf_path),
                format="Letter",
                print_background=True,
                margin={"top": "0.5in", "bottom": "0.5in", "left": "0.55in", "right": "0.55in"},
            )
        finally:
            browser.close()

    return pdf_path
