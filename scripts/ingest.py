"""Idempotently ingest hourly weather and air quality for Maharashtra cities."""
from __future__ import annotations

import argparse
import json
import logging
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

ROOT = Path(__file__).resolve().parents[1]
WEATHER_URL = "https://api.open-meteo.com/v1/forecast"
AIR_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
WEATHER_VARS = ["temperature_2m", "relative_humidity_2m", "precipitation", "wind_speed_10m"]
AIR_VARS = ["us_aqi", "european_aqi", "pm2_5", "pm10", "nitrogen_dioxide", "ozone"]
LOG = logging.getLogger("weather_pipeline")


def configure_logging() -> None:
    log_dir = ROOT / "logs"
    log_dir.mkdir(exist_ok=True)
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        handlers=[logging.StreamHandler(), logging.FileHandler(log_dir / "pipeline.log", encoding="utf-8")],
    )


def get_json(session: requests.Session, url: str, params: dict[str, Any], retries: int = 4) -> dict[str, Any]:
    """GET with bounded exponential backoff for transient errors and rate limits."""
    for attempt in range(retries):
        try:
            response = session.get(url, params=params, timeout=(10, 45))
            if response.status_code == 429 or response.status_code >= 500:
                raise requests.HTTPError(f"Transient HTTP {response.status_code}", response=response)
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict) or "hourly" not in payload:
                raise ValueError("API response did not contain an hourly object")
            return payload
        except (requests.RequestException, ValueError) as exc:
            last_attempt = attempt == retries - 1
            LOG.warning("request_failed attempt=%d/%d url=%s error=%s", attempt + 1, retries, url, exc)
            if last_attempt:
                raise
            time.sleep(min(2**attempt, 20))
    raise RuntimeError("retry loop ended unexpectedly")


def rows_from_payload(city: str, payload: dict[str, Any], kind: str) -> list[dict[str, Any]]:
    hourly = payload["hourly"]
    timestamps = hourly.get("time", [])
    fields = WEATHER_VARS if kind == "weather" else AIR_VARS
    unit_fields = payload.get("hourly_units", {})
    rows: list[dict[str, Any]] = []
    for index, stamp in enumerate(timestamps):
        parsed_stamp = datetime.fromisoformat(stamp)
        if parsed_stamp.tzinfo is None:
            parsed_stamp = parsed_stamp.replace(tzinfo=timezone.utc)
        row: dict[str, Any] = {"city": city, "observed_at": parsed_stamp.astimezone(timezone.utc)}
        for field in fields:
            values = hourly.get(field)
            row[field] = values[index] if values and index < len(values) else None
        row["payload"] = json.dumps({"units": unit_fields, "hourly": {field: row[field] for field in fields}})
        rows.append(row)
    return rows


def execute_batch(connection, query: str, rows: list[dict[str, Any]]) -> int:
    if not rows:
        return 0
    result = connection.execute(text(query), rows)
    return result.rowcount or len(rows)


WEATHER_UPSERT = """
INSERT INTO raw.weather_hourly (city, observed_at, temperature_c, relative_humidity_pct,
 precipitation_mm, wind_speed_kmh, fetched_at, payload)
VALUES (:city, :observed_at, :temperature_2m, :relative_humidity_2m,
 :precipitation, :wind_speed_10m, now(), CAST(:payload AS jsonb))
ON CONFLICT (city, observed_at) DO UPDATE SET
 temperature_c=EXCLUDED.temperature_c, relative_humidity_pct=EXCLUDED.relative_humidity_pct,
 precipitation_mm=EXCLUDED.precipitation_mm, wind_speed_kmh=EXCLUDED.wind_speed_kmh,
 fetched_at=now(), payload=EXCLUDED.payload
"""
AIR_UPSERT = """
INSERT INTO raw.air_quality_hourly (city, observed_at, us_aqi, european_aqi, pm2_5_ugm3,
 pm10_ugm3, nitrogen_dioxide_ugm3, ozone_ugm3, fetched_at, payload)
VALUES (:city, :observed_at, :us_aqi, :european_aqi, :pm2_5, :pm10, :nitrogen_dioxide,
 :ozone, now(), CAST(:payload AS jsonb))
ON CONFLICT (city, observed_at) DO UPDATE SET
 us_aqi=EXCLUDED.us_aqi, european_aqi=EXCLUDED.european_aqi, pm2_5_ugm3=EXCLUDED.pm2_5_ugm3,
 pm10_ugm3=EXCLUDED.pm10_ugm3, nitrogen_dioxide_ugm3=EXCLUDED.nitrogen_dioxide_ugm3,
 ozone_ugm3=EXCLUDED.ozone_ugm3, fetched_at=now(), payload=EXCLUDED.payload
"""


def main() -> None:
    # Prefer this project's .env over stale DATABASE_URL values in a parent shell.
    load_dotenv(ROOT / ".env", override=True)
    configure_logging()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=2, help="recent hourly overlap/backfill window (1–7 days)")
    args = parser.parse_args()
    if not 1 <= args.days <= 7:
        parser.error("--days must be between 1 and 7")
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        parser.error("DATABASE_URL is required (copy .env.example to .env first)")
    cities = json.loads((ROOT / "config" / "cities.json").read_text(encoding="utf-8"))
    engine = create_engine(database_url, pool_pre_ping=True)
    with engine.begin() as connection:
        connection.exec_driver_sql((ROOT / "sql" / "01_schemas_tables.sql").read_text(encoding="utf-8"))
        connection.exec_driver_sql((ROOT / "sql" / "02_views.sql").read_text(encoding="utf-8"))
    failures: list[str] = []
    with requests.Session() as session, engine.begin() as connection:
        session.headers.update({"User-Agent": "maharashtra-weather-capstone/1.0 (Open-Meteo client)"})
        for city in cities:
            params = {"latitude": city["latitude"], "longitude": city["longitude"],
                      "timezone": city["timezone"], "past_days": args.days,
                      "forecast_days": 1, "hourly": ",".join(WEATHER_VARS)}
            try:
                weather = get_json(session, WEATHER_URL, params)
                n_weather = execute_batch(connection, WEATHER_UPSERT, rows_from_payload(city["city"], weather, "weather"))
                air_params = {**params, "hourly": ",".join(AIR_VARS)}
                air = get_json(session, AIR_URL, air_params)
                n_air = execute_batch(connection, AIR_UPSERT, rows_from_payload(city["city"], air, "air"))
                LOG.info("city_ingested city=%s weather_rows=%d air_rows=%d", city["city"], n_weather, n_air)
            except Exception:
                LOG.exception("city_ingest_failed city=%s", city["city"])
                failures.append(city["city"])
    engine.dispose()
    if failures:
        raise SystemExit(f"Pipeline completed with failures for: {', '.join(failures)}")
    LOG.info("pipeline_completed cities=%d at=%s", len(cities), datetime.now(timezone.utc).isoformat())


if __name__ == "__main__":
    main()
