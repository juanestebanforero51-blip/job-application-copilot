from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    gemini_request_delay_sec: float = 4.5

    profile_path: Path = Path("data/perfil_maestro.json")
    rules_path: Path = Path("data/rules_filter.json")
    sqlite_db_path: Path = Path("data/jobs.db")
    cv_output_dir: Path = Path("output/cvs")

    min_fit_score_for_cv: int = 7
    max_jobs_per_run: int = 15

    google_sheets_enabled: bool = False
    google_service_account_file: Path = Path("credentials.json")
    google_sheet_id: str = ""
    google_sheet_tab: str = "Postulaciones"

    gmail_imap_enabled: bool = False
    gmail_imap_user: str = ""
    gmail_imap_app_password: str = ""
    gmail_imap_label: str = "JobAlerts"


settings = Settings()
