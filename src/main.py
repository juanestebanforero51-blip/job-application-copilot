from __future__ import annotations

import argparse
from rich.console import Console
from rich.table import Table

from src.agents.cv_tailor import CVTailorAgent, build_deterministic_fallback_plan
from src.agents.evaluator import JobEvaluatorAgent
from src.agents.gemini_client import StructuredGeminiClient
from src.collectors.gmail_imap import fetch_gmail_job_alerts
from src.collectors.public_sources import PreFilter, collect_all_public_jobs
from src.config import settings
from src.rendering.pdf_builder import build_cv_pdf
from src.schemas.profile import load_master_profile
from src.storage.sheets_tracker import GoogleSheetsTracker
from src.storage.sqlite_repo import SQLiteJobRepository

console = Console()


def run_ingestion(repo: SQLiteJobRepository) -> int:
    prefilter = PreFilter(settings.rules_path)
    jobs = collect_all_public_jobs()

    if settings.gmail_imap_enabled:
        gmail_jobs = fetch_gmail_job_alerts(
            user=settings.gmail_imap_user,
            app_password=settings.gmail_imap_app_password,
            label=settings.gmail_imap_label,
        )
        jobs.extend(gmail_jobs)

    inserted_new = 0
    inserted_filtered = 0
    duplicates = 0

    for job in jobs:
        if repo.exists(job.dedup_hash):
            duplicates += 1
            continue
        passed, reason = prefilter.check(job)
        status = "NEW" if passed else "PREFILTERED_OUT"
        if repo.insert_if_new(job, status=status, prefilter_reason=reason):
            if passed:
                inserted_new += 1
            else:
                inserted_filtered += 1

    console.print(
        f"[bold]Ingesta completada:[/bold] Recolectadas={len(jobs)} | "
        f"Nuevas aptas LLM=[green]{inserted_new}[/green] | "
        f"Descartadas ($0)={inserted_filtered} | Duplicadas={duplicates}"
    )
    return inserted_new


def run_full_pipeline(skip_ingest: bool = False) -> None:
    profile = load_master_profile(settings.profile_path)
    repo = SQLiteJobRepository(settings.sqlite_db_path)

    if not skip_ingest:
        run_ingestion(repo)

    pending = repo.get_pending_evaluation(limit=settings.max_jobs_per_run)
    if not pending:
        console.print("[yellow]No hay vacantes pendientes con estado NEW para evaluar.[/yellow]")
        return

    gemini = StructuredGeminiClient(
        api_key=settings.gemini_api_key,
        model=settings.gemini_model,
        request_delay_sec=settings.gemini_request_delay_sec,
    )
    evaluator = JobEvaluatorAgent(
        gemini=gemini,
        profile=profile,
        min_score_for_cv=settings.min_fit_score_for_cv,
    )
    tailor = CVTailorAgent(gemini=gemini, profile=profile)
    sheets = GoogleSheetsTracker(
        enabled=settings.google_sheets_enabled,
        service_account_file=settings.google_service_account_file,
        sheet_id=settings.google_sheet_id,
        tab_name=settings.google_sheet_tab,
    )

    console.print(f"[cyan]Evaluando {len(pending)} vacantes con {settings.gemini_model}...[/cyan]")

    for idx, row in enumerate(pending, start=1):
        console.print(f"\n[{idx}/{len(pending)}] [bold]{row['company']}[/bold] — {row['title']}")
        try:
            evaluation = evaluator.evaluate(row)
        except Exception as exc:
            console.print(f"[red]Error evaluando vacante:[/red] {exc}")
            continue

        console.print(
            f"  Score: [bold]{evaluation.fit_score}/10[/bold] | "
            f"Decisión: [bold]{evaluation.decision}[/bold] | "
            f"Track: {evaluation.role_track_match}"
        )
        console.print(f"  Razón: {evaluation.decision_rationale}")

        cv_pdf_path: str | None = None
        if evaluation.decision == "GENERAR_CV":
            plan = tailor.tailor(row, evaluation)
            pdf_file = build_cv_pdf(
                profile=profile,
                plan=plan,
                company=row["company"],
                role_title=row["title"],
                output_dir=settings.cv_output_dir,
            )
            cv_pdf_path = str(pdf_file)
            console.print(f"  [green]PDF generado:[/green] {cv_pdf_path}")

        repo.save_evaluation(row["dedup_hash"], evaluation, cv_pdf_path=cv_pdf_path)

        if evaluation.decision in ("GENERAR_CV", "REVISAR_MANUAL"):
            synced = sheets.log_job(row, evaluation, cv_pdf_path=cv_pdf_path)
            if synced:
                console.print("  [blue]Sincronizado en Google Sheets.[/blue]")


def run_sample_cv(track: str, lang: str) -> None:
    profile = load_master_profile(settings.profile_path)
    plan = build_deterministic_fallback_plan(profile, track_id=track, language=lang)
    pdf_path = build_cv_pdf(
        profile=profile,
        plan=plan,
        company="Sample",
        role_title=track,
        output_dir=settings.cv_output_dir,
    )
    console.print(f"[green]CV de muestra generado (sin gastar tokens):[/green] {pdf_path}")


def show_stats() -> None:
    repo = SQLiteJobRepository(settings.sqlite_db_path)
    stats = repo.get_stats()
    console.print("[bold]Resumen SQLite:[/bold]", stats)

    matches = repo.get_recent_matches(limit=15)
    if not matches:
        console.print("[yellow]Aún no hay vacantes evaluadas como GENERAR_CV o REVISAR_MANUAL.[/yellow]")
        return

    table = Table(title="Mejores vacantes detectadas (Human-in-the-Loop)")
    table.add_column("Score", justify="center", style="bold green")
    table.add_column("Decisión", style="cyan")
    table.add_column("Empresa", style="magenta")
    table.add_column("Rol", style="white")
    table.add_column("CV PDF", style="yellow")

    for m in matches:
        table.add_row(
            str(m["fit_score"]),
            str(m["decision"]),
            m["company"],
            m["title"],
            m["cv_pdf_path"] or "-",
        )
    console.print(table)


def main() -> None:
    parser = argparse.ArgumentParser(description="Job Application Copilot CLI")
    parser.add_argument(
        "--mode",
        choices=["ingest", "run", "evaluate-only", "sample-cv", "stats"],
        default="ingest",
        help="ingest: solo recolectar | run: pipeline completo | evaluate-only: evaluar pendientes | sample-cv: probar PDF offline | stats: ver resumen",
    )
    parser.add_argument(
        "--track",
        default="track_ai_automation",
        choices=["track_ai_automation", "track_junior_data", "track_junior_python_backend"],
    )
    parser.add_argument("--lang", default="en", choices=["en", "es"])
    args = parser.parse_args()

    if args.mode == "ingest":
        repo = SQLiteJobRepository(settings.sqlite_db_path)
        run_ingestion(repo)
    elif args.mode == "run":
        run_full_pipeline(skip_ingest=False)
    elif args.mode == "evaluate-only":
        run_full_pipeline(skip_ingest=True)
    elif args.mode == "sample-cv":
        run_sample_cv(track=args.track, lang=args.lang)
    elif args.mode == "stats":
        show_stats()


if __name__ == "__main__":
    main()
