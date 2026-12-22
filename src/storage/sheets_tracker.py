from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import gspread
from google.oauth2.service_account import Credentials

from src.schemas.evaluation import JobEvaluationResult

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

HEADERS = [
    "Fecha",
    "Estado Postulación",
    "Score",
    "Decisión IA",
    "Track",
    "Empresa",
    "Rol",
    "Fuente",
    "Ubicación",
    "URL Vacante",
    "Archivo CV PDF",
    "Resumen Evaluación",
    "Keywords Faltantes",
    "Hash ID",
]


class GoogleSheetsTracker:
    def __init__(
        self,
        enabled: bool,
        service_account_file: Path,
        sheet_id: str,
        tab_name: str = "Postulaciones",
    ) -> None:
        self.enabled = enabled and bool(sheet_id) and service_account_file.exists()
        self._ws = None
        self._existing_hashes: set[str] = set()

        if not self.enabled:
            return

        creds = Credentials.from_service_account_file(str(service_account_file), scopes=SCOPES)
        client = gspread.authorize(creds)
        spreadsheet = client.open_by_key(sheet_id)
        try:
            self._ws = spreadsheet.worksheet(tab_name)
        except gspread.WorksheetNotFound:
            self._ws = spreadsheet.add_worksheet(title=tab_name, rows=500, cols=len(HEADERS))

        existing_header = self._ws.row_values(1)
        if existing_header != HEADERS:
            self._ws.update("A1", [HEADERS])

        hash_col = self._ws.col_values(len(HEADERS))
        self._existing_hashes = {h.strip() for h in hash_col[1:] if h.strip()}

    def log_job(
        self,
        job_row: dict[str, Any],
        evaluation: JobEvaluationResult,
        cv_pdf_path: str | None = None,
    ) -> bool:
        if not self.enabled or self._ws is None:
            return False

        dedup_hash = job_row["dedup_hash"]
        if dedup_hash in self._existing_hashes:
            return False

        missing_str = ", ".join(
            f"{m.keyword} ({m.severity})" for m in evaluation.missing_keywords
        )
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        initial_human_status = (
            "Pendiente revisar PDF" if cv_pdf_path else "Revisar manualmente"
        )

        row = [
            today,
            initial_human_status,
            evaluation.fit_score,
            evaluation.decision,
            evaluation.role_track_match,
            job_row["company"],
            job_row["title"],
            job_row["source"],
            job_row.get("location_raw", ""),
            job_row["url"],
            cv_pdf_path or "",
            evaluation.decision_rationale,
            missing_str,
            dedup_hash,
        ]
        self._ws.append_row(row, value_input_option="USER_ENTERED")
        self._existing_hashes.add(dedup_hash)
        return True
