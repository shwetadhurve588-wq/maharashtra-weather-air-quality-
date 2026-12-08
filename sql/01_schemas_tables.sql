CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS staging;
CREATE SCHEMA IF NOT EXISTS analytics;

CREATE TABLE IF NOT EXISTS raw.weather_hourly (
    city text NOT NULL,
    observed_at timestamptz NOT NULL,
    temperature_c double precision,
    relative_humidity_pct double precision,
    precipitation_mm double precision,
    wind_speed_kmh double precision,
    source text NOT NULL DEFAULT 'open-meteo',
    fetched_at timestamptz NOT NULL DEFAULT now(),
    payload jsonb NOT NULL DEFAULT '{}'::jsonb,
    PRIMARY KEY (city, observed_at)
);

CREATE TABLE IF NOT EXISTS raw.air_quality_hourly (
    city text NOT NULL,
    observed_at timestamptz NOT NULL,
    us_aqi double precision,
    european_aqi double precision,
    pm2_5_ugm3 double precision,
    pm10_ugm3 double precision,
    nitrogen_dioxide_ugm3 double precision,
    ozone_ugm3 double precision,
    source text NOT NULL DEFAULT 'open-meteo-cams',
    fetched_at timestamptz NOT NULL DEFAULT now(),
    payload jsonb NOT NULL DEFAULT '{}'::jsonb,
    PRIMARY KEY (city, observed_at)
);

CREATE INDEX IF NOT EXISTS weather_hourly_observed_idx ON raw.weather_hourly (observed_at);
CREATE INDEX IF NOT EXISTS air_quality_hourly_observed_idx ON raw.air_quality_hourly (observed_at);
