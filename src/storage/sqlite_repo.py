from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.schemas.evaluation import JobEvaluationResult
from src.schemas.job import RawJobPosting


class SQLiteJobRepository:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS jobs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    dedup_hash TEXT UNIQUE NOT NULL,
                    source TEXT NOT NULL,
                    external_id TEXT,
                    title TEXT NOT NULL,
                    company TEXT NOT NULL,
                    url TEXT NOT NULL,
                    location_raw TEXT,
                    salary_raw TEXT,
                    published_at TEXT,
                    description_text TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'NEW',
                    prefilter_reason TEXT,
                    fit_score INTEGER,
                    decision TEXT,
                    evaluation_json TEXT,
                    cv_pdf_path TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status)")

    def exists(self, dedup_hash: str) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM jobs WHERE dedup_hash = ?",
                (dedup_hash,),
            ).fetchone()
            return row is not None

    def insert_if_new(
        self,
        job: RawJobPosting,
        status: str = "NEW",
        prefilter_reason: str | None = None,
    ) -> bool:
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT OR IGNORE INTO jobs (
                    dedup_hash, source, external_id, title, company, url,
                    location_raw, salary_raw, published_at, description_text,
                    status, prefilter_reason, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    job.dedup_hash,
                    job.source,
                    job.external_id,
                    job.title,
                    job.company,
                    job.url,
                    job.location_raw,
                    job.salary_raw,
                    job.published_at,
                    job.description_text,
                    status,
                    prefilter_reason,
                    now,
                    now,
                ),
            )
            return cursor.rowcount == 1

    def get_pending_evaluation(self, limit: int = 15) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM jobs
                WHERE status = 'NEW'
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def save_evaluation(
        self,
        dedup_hash: str,
        evaluation: JobEvaluationResult,
        cv_pdf_path: str | None = None,
    ) -> None:
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        status = "CV_GENERATED" if cv_pdf_path else f"EVALUATED_{evaluation.decision}"
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE jobs
                SET status = ?,
                    fit_score = ?,
                    decision = ?,
                    evaluation_json = ?,
                    cv_pdf_path = ?,
                    updated_at = ?
                WHERE dedup_hash = ?
                """,
                (
                    status,
                    evaluation.fit_score,
                    evaluation.decision,
                    evaluation.model_dump_json(),
                    cv_pdf_path,
                    now,
                    dedup_hash,
                ),
            )

    def get_stats(self) -> dict[str, int]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT status, COUNT(*) AS total FROM jobs GROUP BY status"
            ).fetchall()
            return {row["status"]: row["total"] for row in rows}

    def get_recent_matches(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT title, company, source, fit_score, decision, cv_pdf_path, url, updated_at
                FROM jobs
                WHERE decision IN ('GENERAR_CV', 'REVISAR_MANUAL')
                ORDER BY fit_score DESC, id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]
