from __future__ import annotations

import json
from pathlib import Path
from pydantic import BaseModel, Field


class LocationInfo(BaseModel):
    city: str
    country: str
    timezone: str
    work_authorization_notes: str


class ContactInfo(BaseModel):
    email: str
    phone: str
    github: str
    linkedin: str = ""


class LanguageItem(BaseModel):
    language: str
    level: str
    level_en: str = ""


class AvailabilityInfo(BaseModel):
    modality: str
    commitment: str
    start_date: str


class CandidateInfo(BaseModel):
    full_name: str
    location: LocationInfo
    contact: ContactInfo
    languages: list[LanguageItem]
    availability: AvailabilityInfo


class TargetProfile(BaseModel):
    id: str
    title_es: str
    title_en: str
    summary_es: str
    summary_en: str


class SkillsInfo(BaseModel):
    primary: list[str]
    secondary: list[str]
    tools_and_platforms: list[str]

    @property
    def all_verified_skills(self) -> set[str]:
        return {
            s.strip().lower()
            for s in (*self.primary, *self.secondary, *self.tools_and_platforms)
        }


class BulletPoint(BaseModel):
    id: str
    text_es: str
    text_en: str
    tags: list[str] = Field(default_factory=list)


class ExperienceItem(BaseModel):
    id: str
    role: str
    company: str
    employment_type: str
    start_date: str
    end_date: str
    relevant_tracks: list[str]
    technologies: list[str]
    bullets: list[BulletPoint]


class ProjectItem(BaseModel):
    id: str
    name: str
    relevant_tracks: list[str]
    technologies: list[str]
    bullets: list[BulletPoint]


class EducationItem(BaseModel):
    id: str
    program: str
    program_en: str = ""
    institution: str
    location: str
    start_date: str | None = None
    end_date: str | None = None
    year: str | None = None
    status: str
    status_en: str


class HardConstraints(BaseModel):
    forbidden_technologies_and_claims: list[str]
    strict_rules: list[str]


class MasterProfile(BaseModel):
    schema_version: str
    candidate: CandidateInfo
    target_profiles: list[TargetProfile]
    skills: SkillsInfo
    experience: list[ExperienceItem]
    projects: list[ProjectItem]
    education: list[EducationItem]
    hard_constraints: HardConstraints

    def experience_by_id(self) -> dict[str, ExperienceItem]:
        return {item.id: item for item in self.experience}

    def projects_by_id(self) -> dict[str, ProjectItem]:
        return {item.id: item for item in self.projects}

    def target_profile_by_id(self, track_id: str) -> TargetProfile:
        for tp in self.target_profiles:
            if tp.id == track_id:
                return tp
        return self.target_profiles[0]

    def all_verified_terms(self) -> set[str]:
        terms = set(self.skills.all_verified_skills)
        for exp in self.experience:
            terms.update(t.strip().lower() for t in exp.technologies)
            for b in exp.bullets:
                terms.update(tag.strip().lower() for tag in b.tags)
        for proj in self.projects:
            terms.update(t.strip().lower() for t in proj.technologies)
            for b in proj.bullets:
                terms.update(tag.strip().lower() for tag in b.tags)
        return terms


def load_master_profile(path: Path) -> MasterProfile:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return MasterProfile.model_validate(raw)
