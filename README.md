# Job Application Copilot (Human-in-the-Loop)

Sistema modular en Python + IA para descubrir vacantes remotas de forma segura (cero bots de auto-clic), evaluar afinidad con salidas JSON estrictas, generar CVs ATS en PDF libres de alucinaciones y llevar seguimiento de postulaciones.

## Arquitectura del Pipeline

1. **Ingesta segura:** APIs públicas (Remotive, Jobicy), feeds RSS (We Work Remotely) y lector opcional de alertas por Gmail IMAP (solo lectura).
2. **Deduplicación + Pre-filtro ($0 tokens):** Hash SHA-256 en SQLite + filtro determinista (`data/rules_filter.json`) antes de tocar el LLM.
3. **Evaluador LLM + Overrides deterministas:** Gemini Structured Outputs (`Pydantic v2`) con reglas en código que bloquean vacantes incompatibles con Colombia o con requisitos excluyentes fuera del stack.
4. **Adaptador de CV anti-alucinaciones:** Reordena experiencia y proyectos por ID desde `data/perfil_maestro.json`, valida que ninguna tecnología prohibida aparezca y renderiza HTML/CSS -> PDF con Playwright Chromium 100% offline.
5. **Tracking Human-in-the-Loop:** Registro en SQLite y sincronización opcional con Google Sheets para revisar cada PDF antes de aplicar manualmente.

## Instalación rápida (Windows 11 / Git Bash)

```bash
python -m venv .venv
source .venv/Scripts/activate
pip install -e ".[dev]"
playwright install chromium
cp .env.example .env
```

## Comandos principales

```bash
# 1. Validar tests unitarios y guardrails anti-alucinaciones
pytest

# 2. Probar diseño del CV en PDF offline (sin gastar API key)
python -m src.main --mode sample-cv --track track_ai_automation --lang en

# 3. Probar solo ingesta + pre-filtro + deduplicación ($0 tokens)
python -m src.main --mode ingest

# 4. Ejecutar el pipeline completo (ingesta + Gemini + PDFs + Sheets)
python -m src.main --mode run

# 5. Ver resumen de mejores vacantes encontradas
python -m src.main --mode stats
```
