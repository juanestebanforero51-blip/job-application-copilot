from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from urllib.parse import urlparse
from pydantic import BaseModel, Field, computed_field


class RawJobPosting(BaseModel):
    source: str
    external_id: str = ""
    title: str
    company: str
    url: str
    location_raw: str = "Remote"
    salary_raw: str = ""
    published_at: str = ""
    tags: list[str] = Field(default_factory=list)
    description_text: str
    collected_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )

    @computed_field
    @property
    def dedup_hash(self) -> str:
        parsed = urlparse(self.url.strip().lower())
        normalized_url = f"{parsed.netloc}{parsed.path}".rstrip("/")
        key = f"{self.company.strip().lower()}|{self.title.strip().lower()}|{normalized_url}"
        return hashlib.sha256(key.encode("utf-8")).hexdigest()
