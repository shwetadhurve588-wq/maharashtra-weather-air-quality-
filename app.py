"""Maharashtra air-quality and weather intelligence dashboard."""
from __future__ import annotations

import os
import re
from datetime import timedelta

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlglot import exp, parse

load_dotenv(override=True)
st.set_page_config(page_title="Maharashtra Air Intelligence", page_icon="🌦️", layout="wide")

st.markdown(
    """
    <style>
      .block-container {max-width: 1500px; padding-top: 1.6rem; padding-bottom: 3rem;}
      [data-testid="stAppViewContainer"] {background: radial-gradient(ellipse at 88% 0%, #17323a 0, #0b121a 42%, #090e14 100%);}
      [data-testid="stSidebar"] {background: linear-gradient(180deg, #101923 0%, #0c131b 100%); border-right: 1px solid #23323d;}
      [data-testid="stMetric"] {background: linear-gradient(145deg, rgba(24,38,49,.96), rgba(14,23,32,.96)); border: 1px solid #263944; border-radius: 15px; padding: 16px 18px; box-shadow: 0 8px 24px rgba(0,0,0,.18);}
      [data-testid="stMetricLabel"] {color: #9db0bd; font-size: .82rem;}
      [data-testid="stMetricValue"] {color: #f4f8fa; font-weight: 700;}
      [data-testid="stTabs"] [role="tablist"] {gap: 8px; border-bottom: 1px solid #24333e;}
      [data-testid="stTabs"] button[role="tab"] {border-radius: 10px 10px 0 0; padding: 10px 16px; color: #9db0bd;}
      [data-testid="stTabs"] button[aria-selected="true"] {color: #72e0c0; border-bottom-color: #72e0c0;}
      .hero {background: linear-gradient(115deg, rgba(22,52,62,.96), rgba(15,26,38,.94) 58%, rgba(28,40,51,.94)); border: 1px solid #2e4c55; border-radius: 20px; padding: 25px 30px; margin: 0 0 22px 0; box-shadow: 0 16px 45px rgba(0,0,0,.22);}
      .hero-kicker {color: #75dfc1; text-transform: uppercase; letter-spacing: .16em; font-size: .72rem; font-weight: 700;}
      .hero-title {color: #f4f8fa; font-size: 2rem; line-height: 1.12; font-weight: 750; margin: 8px 0 9px;}
      .hero-copy {color: #aebfc9; font-size: .96rem; margin: 0;}
      .section-note {color: #91a3b0; font-size: .9rem; margin-top: -.5rem; margin-bottom: 1rem;}
      .status-pill {display:inline-block; border:1px solid #32695e; background:rgba(44,126,103,.18); color:#83e5c8; border-radius:999px; padding:6px 11px; font-size:.75rem; font-weight:650;}
      div[data-testid="stDataFrame"] {border:1px solid #263944; border-radius:12px; overflow:hidden;}
      .stAlert {border-radius: 12px;}
      footer {visibility: hidden;}
    </style>
    """,
    unsafe_allow_html=True,
)

VIEW = "analytics.city_daily_trends"
ALLOWED_VIEWS = {"city_daily_trends", "daily_city_metrics", "pollution_alerts"}
CITY_COLORS = {"Nagpur": "#78DCC2", "Pune": "#72A7F8", "Mumbai": "#FFB454", "Nashik": "#C49BFF"}
CATEGORY_COLORS = {
    "Good": "#60D6A8", "Moderate": "#E7C65A", "Unhealthy for Sensitive Groups": "#F6A44A",
    "Unhealthy": "#F16D62", "Very Unhealthy": "#BE78D1", "Hazardous": "#8E5DA8", "Unknown": "#718096",
}


@st.cache_resource
def get_engine(database_url: str):
    return create_engine(database_url, pool_pre_ping=True)


@st.cache_data(ttl=300)
def load_metrics(database_url: str) -> pd.DataFrame:
    return pd.read_sql(text(f"SELECT * FROM {VIEW} ORDER BY local_date, city"), get_engine(database_url))


def style_chart(fig, height: int = 360):
    fig.update_layout(
        template="plotly_dark", height=height, margin=dict(l=12, r=12, t=25, b=10),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Inter, Segoe UI, sans-serif", color="#b8c7d0", size=12),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
        hoverlabel=dict(bgcolor="#16232d", bordercolor="#3b5663", font_color="#f3f7f9"),
    )
    fig.update_xaxes(showgrid=False, zeroline=False, linecolor="#344650")
    fig.update_yaxes(gridcolor="rgba(130,155,170,.12)", zeroline=False, linecolor="#344650")
    return fig


def sql_for_question(question: str, api_key: str | None) -> str:
    """Generate one read-only analytics query; no key means a deterministic demo query."""
    if not api_key:
        lowered = question.lower()
        city = next((name for name in ("Nagpur", "Pune", "Mumbai", "Nashik") if name.lower() in lowered), "Nagpur")
        days = 7 if re.search(r"week|7\s*day|last week", question, re.I) else 30
        if not any(name.lower() in lowered for name in ("Nagpur", "Pune", "Mumbai", "Nashik")) and re.search(r"which city|highest city|city.*highest", lowered):
            return (
                "SELECT city, local_date, avg_us_aqi, max_us_aqi, aqi_category "
                f"FROM analytics.city_daily_trends WHERE local_date >= CURRENT_DATE - INTERVAL '{days} days' "
                "ORDER BY avg_us_aqi DESC NULLS LAST LIMIT 1"
            )
        if "pm2.5" in lowered or "pm2_5" in lowered:
            return (
                "SELECT city, local_date, avg_pm2_5_ugm3, avg_us_aqi "
                f"FROM analytics.city_daily_trends WHERE city = '{city}' "
                f"AND local_date >= CURRENT_DATE - INTERVAL '{days} days' "
                "ORDER BY local_date DESC LIMIT 100"
            )
        return (
            "SELECT city, local_date, avg_us_aqi, max_us_aqi, aqi_category "
            f"FROM analytics.city_daily_trends WHERE city = '{city}' "
            f"AND local_date >= CURRENT_DATE - INTERVAL '{days} days' "
            "ORDER BY avg_us_aqi DESC NULLS LAST LIMIT 1"
        )
    from openai import OpenAI

    client = OpenAI(api_key=api_key)
    response = client.chat.completions.create(
        model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"), temperature=0,
        messages=[
            {"role": "system", "content": "Write exactly one PostgreSQL SELECT query, no markdown. Query only analytics.city_daily_trends, analytics.daily_city_metrics, or analytics.pollution_alerts. Available columns in city_daily_trends: city, local_date, avg_temperature_c, max_temperature_c, avg_humidity_pct, precipitation_mm, avg_wind_speed_kmh, avg_us_aqi, max_us_aqi, avg_european_aqi, avg_pm2_5_ugm3, avg_pm10_ugm3, aqi_category, aqi_observation_count, aqi_7d_moving_avg, pollution_rank. Use Asia/Kolkata local dates. Always order results and keep queries concise."},
            {"role": "user", "content": question},
        ],
    )
    return response.choices[0].message.content or ""


def validate_select(sql: str) -> str:
    """Allow one bounded SELECT over the explicit analytics-view allowlist."""
    statements = parse(sql, read="postgres")
    if len(statements) != 1 or not isinstance(statements[0], exp.Select):
        raise ValueError("Only one SELECT query is allowed.")
    query = statements[0]
    tables = list(query.find_all(exp.Table))
    if not tables:
        raise ValueError("The query must read from an approved analytics view.")
    for table in tables:
        if table.name not in ALLOWED_VIEWS or table.db != "analytics":
            raise ValueError("Query references a table outside the analytics allowlist.")
    for node in query.walk():
        if isinstance(node, (exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Create, exp.Command, exp.Into, exp.Copy)):
            raise ValueError("Mutating SQL is not allowed.")
    query.set("limit", exp.Limit(expression=exp.Literal.number(100)))
    return query.sql(dialect="postgres")


database_url = os.getenv("DATABASE_URL", "")
if not database_url:
    st.markdown('<div class="hero"><div class="hero-kicker">Setup required</div><div class="hero-title">Connect your data source</div><p class="hero-copy">Set DATABASE_URL in .env, run the ingestion pipeline, then refresh this page.</p></div>', unsafe_allow_html=True)
    st.code("python -m scripts.ingest --days 7\nstreamlit run app.py", language="powershell")
    st.stop()

try:
    data = load_metrics(database_url)
except Exception as exc:
    st.error("Could not load the analytics views. Check the PostgreSQL connection and run ingestion.")
    with st.expander("Connection details"):
        st.code(str(exc))
    st.stop()

if data.empty:
    st.warning("Database connected, but no daily metrics are available yet. Run `python -m scripts.ingest --days 7`.")
    st.stop()

data["local_date"] = pd.to_datetime(data["local_date"])
min_available = data["local_date"].min().date()
max_available = data["local_date"].max().date()
all_cities = sorted(data["city"].dropna().unique().tolist())

with st.sidebar:
    st.markdown("### 🌦️ Air Intelligence")
    st.caption("MAHARASHTRA · LIVE ANALYTICS")
    st.divider()
    cities = st.multiselect("Cities", all_cities, default=all_cities, help="Select one or more cities to compare.")
    period = st.selectbox("Time window", ["Last 7 days", "Last 30 days", "All available", "Custom range"], index=0)
    if period == "Custom range":
        date_range = st.date_input("Local dates", value=(min_available, max_available), min_value=min_available, max_value=max_available)
        if isinstance(date_range, tuple) and len(date_range) == 2:
            start_day, end_day = date_range
        else:
            start_day = end_day = date_range
    elif period == "All available":
        start_day, end_day = min_available, max_available
    else:
        day_count = 7 if period == "Last 7 days" else 30
        start_day, end_day = max(min_available, max_available - timedelta(days=day_count - 1)), max_available
    st.divider()
    st.caption(f"Data coverage  ·  {min_available:%d %b} — {max_available:%d %b %Y}")
    st.caption("Source: Open-Meteo · CAMS model")

filtered = data[data["city"].isin(cities) & data["local_date"].dt.date.between(start_day, end_day)].copy()
if filtered.empty:
    st.warning("No observations match these filters. Select another city or time window.")
    st.stop()

latest_rows = filtered.sort_values("local_date").groupby("city", as_index=False).tail(1)
worst = filtered.loc[filtered["avg_us_aqi"].idxmax()] if filtered["avg_us_aqi"].notna().any() else None
alerts = filtered[(filtered["avg_us_aqi"] >= 100) | ((filtered["aqi_7d_moving_avg"] >= 1) & (filtered["avg_us_aqi"] >= 1.25 * filtered["aqi_7d_moving_avg"]))]
latest_mean = latest_rows["avg_us_aqi"].mean()
worst_latest = latest_rows.loc[latest_rows["avg_us_aqi"].idxmax()] if latest_rows["avg_us_aqi"].notna().any() else None

st.markdown(
    f'<div class="hero"><div class="hero-kicker">Environmental monitoring · India Standard Time</div>'
    f'<div class="hero-title">Maharashtra Air &amp; Weather Intelligence</div>'
    f'<p class="hero-copy">Pollution patterns across {len(cities)} selected cities · Modelled air quality and daily weather in one view.</p></div>',
    unsafe_allow_html=True,
)

k1, k2, k3, k4 = st.columns(4)
k1.metric("Latest area AQI", "—" if pd.isna(latest_mean) else f"{latest_mean:.0f}", help="Mean of each selected city's most recent daily mean US AQI.")
k2.metric("Highest city today", "—" if worst_latest is None else worst_latest["city"], "No AQI" if worst_latest is None else f"AQI {worst_latest['avg_us_aqi']:.0f}")
k3.metric("High-pollution days", f"{int((filtered['avg_us_aqi'] >= 100).sum())}", f"{int(len(alerts))} alert conditions")
k4.metric("Latest data date", f"{max_available:%d %b %Y}", f"{len(filtered)} city-days in view")

overview_tab, city_tab, alerts_tab, explore_tab, ai_tab = st.tabs(["Overview", "City detail", "Alerts", "Explore", "AI analyst"])

with overview_tab:
    st.subheader("Air quality trend")
    st.markdown('<p class="section-note">Daily mean US AQI with its 7-day baseline. Shaded bands mark broad AQI ranges.</p>', unsafe_allow_html=True)
    trend = go.Figure()
    trend.add_hrect(y0=0, y1=50, fillcolor="#36b989", opacity=.07, line_width=0, layer="below")
    trend.add_hrect(y0=50, y1=100, fillcolor="#d8b449", opacity=.06, line_width=0, layer="below")
    trend.add_hrect(y0=100, y1=150, fillcolor="#f28d46", opacity=.055, line_width=0, layer="below")
    trend.add_hline(y=100, line_dash="dot", line_color="#e38157", opacity=.65, annotation_text="AQI 100", annotation_position="top left")
    for city in cities:
        series = filtered[filtered["city"] == city].sort_values("local_date")
        color = CITY_COLORS.get(city, "#80b9d8")
        trend.add_trace(go.Scatter(x=series["local_date"], y=series["avg_us_aqi"], name=city, mode="lines+markers", line=dict(color=color, width=2.5), marker=dict(size=7), hovertemplate="%{x|%d %b}<br>US AQI %{y:.0f}<extra>" + city + "</extra>"))
        trend.add_trace(go.Scatter(x=series["local_date"], y=series["aqi_7d_moving_avg"], name=f"{city} · 7d avg", mode="lines", line=dict(color=color, width=1.5, dash="dash"), opacity=.58, hovertemplate="%{x|%d %b}<br>7-day avg %{y:.0f}<extra>" + city + "</extra>"))
    trend.update_layout(yaxis_title="US AQI", xaxis_title="Local date", hovermode="x unified", legend=dict(orientation="h", y=1.12, x=0))
    st.plotly_chart(style_chart(trend, 420), use_container_width=True, config={"displayModeBar": False})

    a, b = st.columns([1.1, .9])
    with a:
        st.subheader("City ranking")
        ranking = filtered.groupby("city", as_index=False).agg(mean_aqi=("avg_us_aqi", "mean"), peak_aqi=("max_us_aqi", "max"), mean_temp=("avg_temperature_c", "mean")).sort_values("mean_aqi")
        rank_fig = px.bar(ranking, x="mean_aqi", y="city", orientation="h", text="mean_aqi", color="city", color_discrete_map=CITY_COLORS, labels={"mean_aqi": "Mean daily US AQI", "city": "City"})
        rank_fig.update_traces(texttemplate="%{text:.0f}", textposition="outside", cliponaxis=False, marker_line_width=0)
        rank_fig.update_layout(showlegend=False, xaxis_title="Mean US AQI", yaxis_title="", xaxis_range=[0, max(120, float(ranking["mean_aqi"].max() or 0) * 1.25)])
        st.plotly_chart(style_chart(rank_fig, 300), use_container_width=True, config={"displayModeBar": False})
    with b:
        st.subheader("Days by AQI category")
        category_counts = filtered.dropna(subset=["aqi_category"]).groupby(["city", "aqi_category"], as_index=False).size()
        if category_counts.empty:
            st.info("No AQI category values in this period.")
        else:
            cat_fig = px.bar(category_counts, x="city", y="size", color="aqi_category", barmode="stack", color_discrete_map=CATEGORY_COLORS,
                             category_orders={"aqi_category": list(CATEGORY_COLORS)}, labels={"size": "City-days", "city": "City", "aqi_category": "Category"})
            cat_fig.update_layout(xaxis_title="", yaxis_title="City-days", legend_title="US AQI category")
            st.plotly_chart(style_chart(cat_fig, 300), use_container_width=True, config={"displayModeBar": False})

    with st.expander("Daily metrics table"):
        display = filtered[["city", "local_date", "avg_us_aqi", "max_us_aqi", "aqi_category", "aqi_7d_moving_avg", "avg_temperature_c", "avg_pm2_5_ugm3"]].sort_values(["local_date", "city"], ascending=[False, True]).copy()
        display["local_date"] = display["local_date"].dt.strftime("%d %b %Y")
        st.dataframe(display, hide_index=True, use_container_width=True, column_config={
            "avg_us_aqi": st.column_config.NumberColumn("Mean AQI", format="%.0f"),
            "max_us_aqi": st.column_config.NumberColumn("Peak AQI", format="%.0f"),
            "aqi_7d_moving_avg": st.column_config.NumberColumn("7-day avg", format="%.1f"),
            "avg_temperature_c": st.column_config.NumberColumn("Mean °C", format="%.1f"),
            "avg_pm2_5_ugm3": st.column_config.NumberColumn("PM2.5 µg/m³", format="%.1f"),
        })

with city_tab:
    st.subheader("City-level conditions")
    city_choice = st.selectbox("Choose a city", cities, label_visibility="collapsed")
    city_data = filtered[filtered["city"] == city_choice].sort_values("local_date").copy()
    latest_city = city_data.iloc[-1]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Latest mean AQI", "—" if pd.isna(latest_city["avg_us_aqi"]) else f"{latest_city['avg_us_aqi']:.0f}", latest_city.get("aqi_category", ""))
    c2.metric("Peak AQI in range", "—" if city_data["max_us_aqi"].isna().all() else f"{city_data['max_us_aqi'].max():.0f}")
    c3.metric("Mean temperature", "—" if city_data["avg_temperature_c"].isna().all() else f"{city_data['avg_temperature_c'].mean():.1f} °C")
    c4.metric("Mean PM2.5", "—" if city_data["avg_pm2_5_ugm3"].isna().all() else f"{city_data['avg_pm2_5_ugm3'].mean():.1f} µg/m³")

    pollutant = city_data.melt(id_vars=["local_date"], value_vars=["avg_pm2_5_ugm3", "avg_pm10_ugm3"], var_name="pollutant", value_name="concentration")
    pollutant["pollutant"] = pollutant["pollutant"].map({"avg_pm2_5_ugm3": "PM2.5", "avg_pm10_ugm3": "PM10"})
    p1, p2 = st.columns([1.3, .9])
    with p1:
        st.markdown("#### AQI and weather")
        weather_fig = go.Figure()
        weather_fig.add_trace(go.Scatter(x=city_data["local_date"], y=city_data["avg_us_aqi"], name="US AQI", mode="lines+markers", line=dict(color="#78DCC2", width=2.6), marker=dict(size=7)))
        weather_fig.add_trace(go.Scatter(x=city_data["local_date"], y=city_data["avg_temperature_c"], name="Temperature °C", mode="lines+markers", yaxis="y2", line=dict(color="#FFB454", width=2, dash="dot"), marker=dict(size=6)))
        weather_fig.update_layout(yaxis=dict(title="US AQI"), yaxis2=dict(title="Temperature °C", overlaying="y", side="right", showgrid=False), hovermode="x unified", legend=dict(orientation="h", y=1.12))
        st.plotly_chart(style_chart(weather_fig, 360), use_container_width=True, config={"displayModeBar": False})
    with p2:
        st.markdown("#### Particulate matter")
        pm_fig = px.line(pollutant, x="local_date", y="concentration", color="pollutant", markers=True,
                         color_discrete_map={"PM2.5": "#C49BFF", "PM10": "#72A7F8"}, labels={"local_date": "Date", "concentration": "µg/m³", "pollutant": "Pollutant"})
        st.plotly_chart(style_chart(pm_fig, 360), use_container_width=True, config={"displayModeBar": False})

    st.markdown("#### Recent daily readings")
    st.dataframe(city_data.sort_values("local_date", ascending=False), hide_index=True, use_container_width=True)

with alerts_tab:
    st.subheader("Pollution watch")
    st.markdown('<p class="section-note">Days flagged at mean US AQI ≥ 100 or ≥ 25% above the rolling 7-day baseline.</p>', unsafe_allow_html=True)
    if alerts.empty:
        st.success("No alert conditions in the selected period.")
    else:
        alert_view = alerts[["city", "local_date", "avg_us_aqi", "max_us_aqi", "aqi_7d_moving_avg", "aqi_category"]].sort_values(["local_date", "avg_us_aqi"], ascending=[False, False]).copy()
        alert_view["alert"] = alert_view.apply(lambda r: "High AQI" if r["avg_us_aqi"] >= 100 else "Above 7-day baseline", axis=1)
        alert_view["local_date"] = alert_view["local_date"].dt.strftime("%d %b %Y")
        st.dataframe(alert_view, hide_index=True, use_container_width=True, column_config={
            "alert": st.column_config.TextColumn("Alert"),
            "avg_us_aqi": st.column_config.NumberColumn("Mean AQI", format="%.0f"),
            "max_us_aqi": st.column_config.NumberColumn("Peak AQI", format="%.0f"),
            "aqi_7d_moving_avg": st.column_config.NumberColumn("7-day baseline", format="%.1f"),
        })
    if worst is not None:
        st.info(f"Highest daily mean in the selected period: **{worst['city']}** · AQI **{worst['avg_us_aqi']:.0f}** on **{worst['local_date']:%d %b %Y}**.")

with explore_tab:
    st.subheader("Explore relationships")
    scatter = filtered.dropna(subset=["avg_temperature_c", "avg_us_aqi"])
    left, right = st.columns([1.25, .75])
    with left:
        if len(scatter) >= 2:
            scatter_fig = px.scatter(scatter, x="avg_temperature_c", y="avg_us_aqi", color="city", size="aqi_observation_count", hover_data=["local_date", "avg_pm2_5_ugm3"], color_discrete_map=CITY_COLORS,
                                     labels={"avg_temperature_c": "Mean temperature (°C)", "avg_us_aqi": "Mean US AQI", "aqi_observation_count": "Hourly readings"})
            st.plotly_chart(style_chart(scatter_fig, 390), use_container_width=True, config={"displayModeBar": False})
        else:
            st.info("Select a wider period with at least two paired temperature and AQI values.")
    with right:
        if len(scatter) >= 2:
            corr = scatter["avg_temperature_c"].corr(scatter["avg_us_aqi"])
            st.metric("Temperature ↔ AQI correlation", f"{corr:.2f}", help="Pearson correlation is descriptive and does not imply causation.")
        outliers = filtered.copy()
        def flag_outliers(group):
            q1, q3 = group["avg_us_aqi"].quantile([.25, .75])
            spread = q3 - q1
            group["iqr_outlier"] = (group["avg_us_aqi"] < q1 - 1.5 * spread) | (group["avg_us_aqi"] > q3 + 1.5 * spread)
            return group
        outliers = outliers.groupby("city", group_keys=False).apply(flag_outliers)
        flagged = outliers[outliers["iqr_outlier"]]
        st.metric("Statistical outliers", f"{len(flagged)}", help="City-specific 1.5×IQR flag; inspect before interpreting as a real pollution event.")
        if not flagged.empty:
            st.dataframe(flagged[["city", "local_date", "avg_us_aqi", "aqi_category"]].sort_values("avg_us_aqi", ascending=False), hide_index=True, use_container_width=True)
    if filtered["local_date"].dt.month.nunique() >= 2:
        seasonal = filtered.assign(month=filtered["local_date"].dt.strftime("%b")).groupby(["city", "month"], as_index=False).agg(mean_aqi=("avg_us_aqi", "mean"))
        st.markdown("#### Month-of-year pattern")
        season_fig = px.line(seasonal, x="month", y="mean_aqi", color="city", markers=True, color_discrete_map=CITY_COLORS, labels={"month": "Month", "mean_aqi": "Mean US AQI"})
        st.plotly_chart(style_chart(season_fig, 290), use_container_width=True, config={"displayModeBar": False})
    else:
        st.caption("Month-of-year seasonality becomes meaningful after collecting several months of data.")

with ai_tab:
    st.subheader("Ask your air-quality data")
    st.markdown('<p class="section-note">Natural-language questions are translated to a bounded, read-only query on approved analytics views.</p>', unsafe_allow_html=True)
    if "chat_history" not in st.session_state:
        st.session_state.chat_history = []
    examples = st.columns(3)
    suggested = ["Nagpur me last week AQI kab sabse kharab tha?", "Which city had the highest AQI?", "Show recent PM2.5 trend for Pune"]
    for col, prompt in zip(examples, suggested):
        with col:
            if st.button(prompt, use_container_width=True):
                st.session_state.pending_question = prompt
    for item in st.session_state.chat_history:
        with st.chat_message(item["role"]):
            st.markdown(item["content"])
            if item.get("sql"):
                with st.expander("Read-only SQL"):
                    st.code(item["sql"], language="sql")
            if item.get("rows"):
                st.dataframe(pd.DataFrame(item["rows"]), hide_index=True, use_container_width=True)
    question = st.chat_input("Ask about AQI, weather, or a pollution spike…")
    question = question or st.session_state.pop("pending_question", None)
    if question:
        st.session_state.chat_history.append({"role": "user", "content": question})
        try:
            sql = validate_select(sql_for_question(question, os.getenv("OPENAI_API_KEY")))
            with get_engine(database_url).connect() as connection, connection.begin():
                connection.exec_driver_sql("SET TRANSACTION READ ONLY")
                answer = pd.read_sql(text(sql), connection)
            if answer.empty:
                summary = "No matching rows found in the current data. Try a broader date range or another city."
            else:
                summary = f"Found {len(answer)} matching row(s). The highest pollution result is shown first."
            st.session_state.chat_history.append({"role": "assistant", "content": summary, "sql": sql, "rows": answer.to_dict(orient="records")})
        except Exception as exc:
            st.session_state.chat_history.append({"role": "assistant", "content": f"I couldn't answer that safely: {exc}"})
        st.rerun()

st.markdown("<br>", unsafe_allow_html=True)
st.caption("Source: Open-Meteo weather and CAMS air-quality model data · Educational analytics, not health guidance.")
