# Power BI report guide

## Connect

Use **Get Data → PostgreSQL database**, enter the database host and `maharashtra_air` database, and choose **Import** for a compact daily report or **DirectQuery** for live views. In Navigator select:

- `analytics.city_daily_trends` for city/date trends and ranks.
- `analytics.pollution_alerts` for alert details.

For deployment, create a dedicated PostgreSQL login with `SELECT` grants on `analytics` views only; avoid embedding a personal password in the PBIX. Refresh credentials in the Power BI Service after publishing. A local laptop PostgreSQL instance is not reachable from Power BI Service without an appropriate network setup.

## Suggested pages

1. **City comparison:** date and city slicers; line chart for `avg_us_aqi` and `aqi_7d_moving_avg`; map or small multiples for city; KPI cards for average and maximum AQI.
2. **AQI category trend:** stacked column by `local_date` and `aqi_category`; legend ordered Good → Hazardous.
3. **Alerts:** table from `analytics.pollution_alerts`, conditional color on `avg_us_aqi`, city/date slicers.
4. **Weather context:** temperature vs AQI scatter, precipitation and humidity trends. Label correlation as descriptive, not causal.

## Example DAX measures

```DAX
Mean Daily US AQI = AVERAGE(city_daily_trends[avg_us_aqi])
Peak Daily US AQI = MAX(city_daily_trends[max_us_aqi])
Cities In Selection = DISTINCTCOUNT(city_daily_trends[city])
Days Above 100 =
    CALCULATE(COUNTROWS(city_daily_trends), city_daily_trends[avg_us_aqi] >= 100)
```

The SQL view already calculates the 7-calendar-day moving average and rank. Use those fields to keep Power BI and Streamlit definitions aligned. Add a visible source note that air-quality values are Open-Meteo/CAMS model outputs.
