CREATE OR REPLACE VIEW staging.weather_hourly_clean AS
SELECT city, observed_at, temperature_c, relative_humidity_pct, precipitation_mm, wind_speed_kmh
FROM raw.weather_hourly
WHERE (temperature_c IS NULL OR temperature_c BETWEEN -30 AND 60)
  AND (relative_humidity_pct IS NULL OR relative_humidity_pct BETWEEN 0 AND 100)
  AND (precipitation_mm IS NULL OR precipitation_mm BETWEEN 0 AND 1000)
  AND (wind_speed_kmh IS NULL OR wind_speed_kmh BETWEEN 0 AND 300);

CREATE OR REPLACE VIEW staging.air_quality_hourly_clean AS
SELECT city, observed_at, us_aqi, european_aqi, pm2_5_ugm3, pm10_ugm3,
       nitrogen_dioxide_ugm3, ozone_ugm3,
       CASE WHEN us_aqi IS NULL THEN 'Unknown'
            WHEN us_aqi <= 50 THEN 'Good'
            WHEN us_aqi <= 100 THEN 'Moderate'
            WHEN us_aqi <= 150 THEN 'Unhealthy for Sensitive Groups'
            WHEN us_aqi <= 200 THEN 'Unhealthy'
            WHEN us_aqi <= 300 THEN 'Very Unhealthy'
            ELSE 'Hazardous' END AS aqi_category
FROM raw.air_quality_hourly
WHERE (us_aqi IS NULL OR us_aqi BETWEEN 0 AND 1000)
  AND (european_aqi IS NULL OR european_aqi BETWEEN 0 AND 500)
  AND (pm2_5_ugm3 IS NULL OR pm2_5_ugm3 BETWEEN 0 AND 5000)
  AND (pm10_ugm3 IS NULL OR pm10_ugm3 BETWEEN 0 AND 10000);

CREATE OR REPLACE VIEW analytics.daily_city_metrics AS
WITH weather AS (
    SELECT city, (observed_at AT TIME ZONE 'Asia/Kolkata')::date AS local_date,
           AVG(temperature_c) AS avg_temperature_c,
           MAX(temperature_c) AS max_temperature_c,
           AVG(relative_humidity_pct) AS avg_humidity_pct,
           SUM(precipitation_mm) AS precipitation_mm,
           AVG(wind_speed_kmh) AS avg_wind_speed_kmh
    FROM staging.weather_hourly_clean
    GROUP BY city, (observed_at AT TIME ZONE 'Asia/Kolkata')::date
), air AS (
    SELECT city, (observed_at AT TIME ZONE 'Asia/Kolkata')::date AS local_date,
           AVG(us_aqi) AS avg_us_aqi,
           MAX(us_aqi) AS max_us_aqi,
           AVG(european_aqi) AS avg_european_aqi,
           AVG(pm2_5_ugm3) AS avg_pm2_5_ugm3,
           AVG(pm10_ugm3) AS avg_pm10_ugm3,
           MODE() WITHIN GROUP (ORDER BY aqi_category) AS aqi_category,
           COUNT(us_aqi) AS aqi_observation_count
    FROM staging.air_quality_hourly_clean
    GROUP BY city, (observed_at AT TIME ZONE 'Asia/Kolkata')::date
)
SELECT COALESCE(w.city, a.city) AS city,
       COALESCE(w.local_date, a.local_date) AS local_date,
       w.avg_temperature_c, w.max_temperature_c, w.avg_humidity_pct,
       w.precipitation_mm, w.avg_wind_speed_kmh,
       a.avg_us_aqi, a.max_us_aqi, a.avg_european_aqi,
       a.avg_pm2_5_ugm3, a.avg_pm10_ugm3, a.aqi_category,
       COALESCE(a.aqi_observation_count, 0) AS aqi_observation_count
FROM weather w FULL OUTER JOIN air a USING (city, local_date);

CREATE OR REPLACE VIEW analytics.city_daily_trends AS
SELECT *,
       AVG(avg_us_aqi) OVER (PARTITION BY city ORDER BY local_date
           RANGE BETWEEN INTERVAL '6 days' PRECEDING AND CURRENT ROW) AS aqi_7d_moving_avg,
       RANK() OVER (PARTITION BY local_date ORDER BY avg_us_aqi DESC NULLS LAST) AS pollution_rank
FROM analytics.daily_city_metrics;

CREATE OR REPLACE VIEW analytics.pollution_alerts AS
SELECT city, local_date, avg_us_aqi, max_us_aqi, aqi_category,
       aqi_7d_moving_avg,
       CASE WHEN avg_us_aqi >= 100 THEN 'High AQI'
            WHEN aqi_7d_moving_avg >= 1 AND avg_us_aqi >= 1.25 * aqi_7d_moving_avg
                THEN 'Above 7-day baseline'
            ELSE NULL END AS alert_reason
FROM analytics.city_daily_trends
WHERE avg_us_aqi >= 100
   OR (aqi_7d_moving_avg >= 1 AND avg_us_aqi >= 1.25 * aqi_7d_moving_avg);
