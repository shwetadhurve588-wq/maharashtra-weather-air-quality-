# Maharashtra Weather & Air Quality Analytics

An end-to-end, daily-updating analytics capstone for Nagpur, Pune, Mumbai and Nashik. It collects hourly weather and air-quality observations from the free Open-Meteo APIs, stores them in PostgreSQL, exposes clean and analytical views, and provides a Streamlit dashboard with an optional natural-language SQL assistant.

> **Data note:** Open-Meteo air-quality values are model estimates/forecasts, not readings from government monitoring stations. Use CPCB/SAFAR station data for regulatory or public-health decisions. The app labels the source and includes attribution.

## Architecture

```text
Open-Meteo Forecast API ─┐
                         ├─ scripts/ingest.py (retry, logs, idempotent upsert)
Open-Meteo Air Quality ──┘                 │
                                           ▼
                               PostgreSQL: raw → staging → analytics
                                  │                     │
                          SQL views / CTEs        Power BI / Streamlit
                                                        │
                                           optional OpenAI Text-to-SQL
```

## Quick start (Docker Desktop)

1. Copy `.env.example` to `.env` and set a strong local `POSTGRES_PASSWORD`. `OPENAI_API_KEY` is optional; without it, the chat uses a built-in safe example query.
2. Start the database: `docker compose up -d db`.
3. Install Python 3.11+ dependencies: `python -m venv .venv`, activate it, then `pip install -r requirements.txt`.
4. Load schemas/views and fetch data: `python -m scripts.ingest --days 7`.
5. Start the dashboard: `streamlit run app.py`.

The first call backfills recent days (up to the selected `--days`, API permitting). Scheduled runs fetch a short overlap and use primary-key upserts, so reruns do not duplicate observations. To shut down PostgreSQL: `docker compose down` (add `-v` only if you intentionally want to delete the database volume).

### Windows setup without Docker

If Docker Desktop is not installed, an existing local PostgreSQL service works too. Open PowerShell and connect with the `postgres` password chosen when PostgreSQL was installed:

```powershell
& 'C:\Program Files\PostgreSQL\14\bin\psql.exe' -h localhost -p 5433 -U postgres -d postgres
```

At the `postgres=#` prompt create the project login and database (enter a password when `\\password` prompts), then exit:

```sql
CREATE ROLE weather_app WITH LOGIN;
\\password weather_app
CREATE DATABASE maharashtra_air OWNER weather_app;
\\q
```

Copy `.env.example` to `.env` and set `DATABASE_URL` to `postgresql+psycopg://weather_app:YOUR_PASSWORD@localhost:5433/maharashtra_air` (URL-encode special characters in the password). This machine's PostgreSQL 14 config uses port 5433; check your `postgresql.conf` if your install uses a different port. Continue with Python dependency installation and ingestion below. If your PostgreSQL installation is a different major version or folder, use its `bin\\psql.exe` path instead.

## Project map

- `scripts/ingest.py` — Open-Meteo requests, retries, response validation, structured logs and PostgreSQL upserts.
- `sql/01_schemas_tables.sql` — `raw`, `staging`, `analytics` schemas and raw tables.
- `sql/02_views.sql` — cleaned hourly views, daily aggregation, 7-day moving average, city ranking and spike flags.
- `app.py` — city/date filters, comparison charts, AQI category trend, alerts and chat.
- `notebooks/01_eda.ipynb` — seasonality, temperature/AQI correlation and outlier workflow against the analytics view.
- `.github/workflows/daily.yml` — daily UTC GitHub Actions schedule (configure repository secrets first).
- `scripts/run_daily.ps1` — Windows Task Scheduler entry point.
- `powerbi/README.md` — Power BI connection, report pages and DAX examples.

## Data model and definitions

- Timestamps are stored as `timestamptz`; API requests use `Asia/Kolkata` so daily boundaries reflect local Maharashtra dates.
- `raw.weather_hourly` stores hourly temperature, humidity, precipitation and wind; `raw.air_quality_hourly` stores US AQI, European AQI and pollutant concentrations.
- `staging.*_clean` views filter impossible readings and normalize AQI category labels. Missing observations remain NULL; they are not replaced with zero.
- `analytics.daily_city_metrics` aggregates hourly values to city/local day; `analytics.city_daily_trends` adds a 7-calendar-day moving average and daily rank. `analytics.pollution_alerts` flags a day when daily US AQI is at least 100 or at least 25% above the previous 7-day mean (with a minimum mean of 1).
- US AQI categories: Good (0–50), Moderate (51–100), Unhealthy for Sensitive Groups (101–150), Unhealthy (151–200), Very Unhealthy (201–300), Hazardous (>300). The SQL alert threshold is a project indicator, not a health advisory.

## Scheduling

**GitHub Actions:** add repository secrets `DATABASE_URL` (a reachable PostgreSQL URL) and optionally `OPENAI_API_KEY` (only needed by the chat host). Enable Actions and adjust `.github/workflows/daily.yml` schedule. GitHub-hosted runners cannot reach a laptop-only database; use a managed/reachable database or the local Windows scheduler instead. `workflow_dispatch` allows a manual run.

**Windows Task Scheduler:** from the project folder, run `scripts\\run_daily.ps1` once manually, then create a daily task whose program is `powershell.exe` and arguments are `-NoProfile -ExecutionPolicy Bypass -File "C:\\path\\to\\project\\scripts\\run_daily.ps1"`. The script activates `.venv`'s interpreter if present and writes logs under `logs/`.

## Text-to-SQL safety

The optional assistant prompts the model with only the analytics view schema, then parses the answer with SQLGlot and accepts a single read-only `SELECT`/`WITH` query over an allowlist of `analytics` views. It rejects mutations, other schemas/tables, multiple statements and unbounded results; the database role should still be read-only in production. The app never executes arbitrary model output without validation. Without an API key, a deterministic example answers the Nagpur last-week question.

## EDA

Open `notebooks/01_eda.ipynb` after installing requirements. Set `DATABASE_URL` in the environment or `.env`, then run all cells. It queries the same analytical view as the dashboard. Seasonality conclusions need multiple months of observations; the initial backfill is intended to validate the pipeline, not establish a climatology.

## API attribution

Weather and air-quality data are provided by [Open-Meteo](https://open-meteo.com/). Air-quality data is based on CAMS forecasts; refer to the [Air Quality API documentation](https://open-meteo.com/en/docs/air-quality-api) and [Weather API documentation](https://open-meteo.com/en/docs). Keep attribution when redistributing this project or its data.
