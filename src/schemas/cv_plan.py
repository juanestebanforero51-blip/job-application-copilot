from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field


class TailoredBullet(BaseModel):
    source_bullet_id: str = Field(
        description="ID exacto del bullet original en perfil_maestro.json."
    )
    tailored_text: str = Field(
        min_length=20,
        max_length=350,
        description="Redacción ajustada al tono de la vacante usando SOLO hechos del bullet original.",
    )
# En TailoredCVPlan:
professional_summary: str = Field(min_length=50, max_length=650)

class TailoredSectionEntry(BaseModel):
    source_id: str = Field(
        description="ID exacto de experience o project en perfil_maestro.json."
    )
    bullets: list[TailoredBullet] = Field(min_length=1, max_length=3)


class TailoredCVPlan(BaseModel):
    language: Literal["es", "en"]
    headline: str = Field(min_length=10, max_length=120)
    professional_summary: str = Field(min_length=50, max_length=450)
    highlighted_skills: list[str] = Field(min_length=4, max_length=15)
    experience_entries: list[TailoredSectionEntry] = Field(min_length=1)
    project_entries: list[TailoredSectionEntry] = Field(min_length=1)
