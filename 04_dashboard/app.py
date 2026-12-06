"""
04_dashboard/app.py
-------------------
WHAT THIS IS  (the last stage: SHOW the data)
    A web dashboard written in Python with Streamlit. It reads the dbt marts
    from BigQuery (dataset "marts") and draws:

        Tab 1  Latin America   map, rankings and tables
        Tab 2  Guatemala       the featured story
        Tab 3  Trends          value of food and malnutrition over the years
        Tab 4  About the data  sources and how the smart score is computed

    ONE GENERAL FILTER in the sidebar (Countries + Foods) drives EVERY chart
    and table on every tab. Empty = all of Latin America / all foods.

    Every money number is in US dollars (the marts are already in USD).

    Streamlit runs this file TOP TO BOTTOM every time you click something.
    The data is downloaded once and kept in memory for 1 hour (st.cache_data),
    so clicking around is fast and BigQuery is not queried again and again.

HOW TO RUN (from the project folder)
    .venv\\Scripts\\streamlit.exe run 04_dashboard/app.py

    A browser tab opens at http://localhost:8501

LOGIN
    On your PC: the key file in .env (GCP_KEYFILE), same as the pipeline.
    In Cloud Run: no key file, the Google libraries use the service account.

OFFLINE / TEST MODE
    Set DASHBOARD_SOURCE=duckdb to read the old local copy
    data/warehouse/smart_nutrition.duckdb instead of BigQuery.
"""

import os

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from dotenv import load_dotenv

# ---------------------------------------------------------------------------
# STEP 1: Page settings and colors
# ---------------------------------------------------------------------------
st.set_page_config(page_title="Smart Nutrition | Latin America", page_icon="🌽", layout="wide")

BLUE = "#257de0"        # main color (Guatemala, retail prices, highlights)
ORANGE = "#f47230"      # wholesale prices
GRAY = "#b4b4b4"        # "everybody else"
PRICE_TYPE_COLORS = {"retail": BLUE, "wholesale": ORANGE}
# Up to 8 countries get their own color (Guatemala is always blue).
# With more than 8 on one chart, the others turn gray (too many colors can't be told apart).
OTHER_COLORS = ["#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]

CHART_LAYOUT = dict(
    plot_bgcolor="white",
    margin=dict(l=10, r=10, t=40, b=10),
    font=dict(size=13),
    hoverlabel=dict(bgcolor="white"),
)

# ---------------------------------------------------------------------------
# STEP 2: Settings from .env (same file the pipeline uses)
# ---------------------------------------------------------------------------
dashboard_folder = os.path.dirname(os.path.abspath(__file__))
project_folder = os.path.dirname(dashboard_folder)

load_dotenv(os.path.join(project_folder, ".env"))
data_source = os.environ.get("DASHBOARD_SOURCE", "bigquery")      # "bigquery" or "duckdb"
project_id = os.environ.get("GCP_PROJECT_ID", "smart-nutrition-jm01")
key_file = os.environ.get("GCP_KEYFILE", "secrets/gcp-key.json")
if not os.path.isabs(key_file):
    key_file = os.path.join(project_folder, key_file)


# ---------------------------------------------------------------------------
# STEP 3: Download the marts (once per hour)
# ---------------------------------------------------------------------------
MART_TABLES = [
    "country_overview",        # 1 row per country
    "smart_score_latest",      # last 12 months per country + food, ranked
    "smart_score_monthly",     # every country + food + month
    "worldbank_country_year",  # stunting etc. per country + year
]


@st.cache_data(ttl=3600, show_spinner="Loading data from BigQuery...")
def load_marts():
    tables = {}

    if data_source == "duckdb":
        import duckdb
        con = duckdb.connect(os.path.join(project_folder, "data", "warehouse", "smart_nutrition.duckdb"), read_only=True)
        for name in MART_TABLES:
            tables[name] = con.sql(f"select * from marts.{name}").df()
        con.close()
        return tables

    from google.cloud import bigquery
    if os.path.exists(key_file):
        client = bigquery.Client.from_service_account_json(key_file, project=project_id)
    else:
        client = bigquery.Client(project=project_id)        # Cloud Run: default credentials
    for name in MART_TABLES:
        tables[name] = client.query(f"select * from `{project_id}.marts.{name}`").to_dataframe()
    return tables


data = load_marts()
overview = data["country_overview"].copy()
latest = data["smart_score_latest"].copy()
monthly = data["smart_score_monthly"].copy()
worldbank = data["worldbank_country_year"].copy()

# Clean up types and names for display
monthly["month"] = pd.to_datetime(monthly["month"])
latest["last_month"] = pd.to_datetime(latest["last_month"])
for df in [overview, latest, monthly, worldbank]:
    df["country"] = df["country"].replace({"Venezuela, RB": "Venezuela"})

# A readable food group name from the USDA match: "maize_grain_white" -> "Maize grain white"
# (WFP names differ by country, e.g. "Maize (white)" vs "Maize (local)", the group is the same)
latest["food_group"] = latest["usda_food"].str.replace("_", " ").str.capitalize()
monthly["food_group"] = monthly["usda_food"].str.replace("_", " ").str.capitalize()

latam_avg_stunting = overview["stunting_pct"].mean()


# ---------------------------------------------------------------------------
# STEP 4: THE GENERAL FILTER (sidebar). Everything below uses it.
# ---------------------------------------------------------------------------
st.sidebar.title("🌽 Smart Nutrition")
st.sidebar.caption("How much nutrition does 1 US dollar buy in Latin America?")

all_countries = sorted(overview["country"].tolist())
chosen_countries = st.sidebar.multiselect("Countries", all_countries, placeholder="All Latin America")
if len(chosen_countries) == 0:
    chosen_countries = all_countries

all_foods = sorted(latest["food_group"].dropna().unique())
chosen_foods = st.sidebar.multiselect("Foods", all_foods, placeholder="All foods")
if len(chosen_foods) == 0:
    chosen_foods = all_foods

filter_label = "All Latin America" if len(chosen_countries) == len(all_countries) else ", ".join(chosen_countries)
if len(chosen_countries) > 3 and len(chosen_countries) < len(all_countries):
    filter_label = f"{len(chosen_countries)} countries"

st.sidebar.markdown("---")
st.sidebar.caption(
    "**Smart score** = how many days of an adult's energy, protein and iron "
    "needs 1 USD buys (average of the three). Higher is better value."
)
st.sidebar.caption("All prices in USD. Data refreshes every night at 00:00 Guatemala time.")

# The filtered tables. Every chart reads from THESE, never from the full ones.
ov = overview[overview["country"].isin(chosen_countries)]
lat = latest[latest["country"].isin(chosen_countries) & latest["food_group"].isin(chosen_foods)]
mon = monthly[monthly["country"].isin(chosen_countries) & monthly["food_group"].isin(chosen_foods)]
wb = worldbank[worldbank["country"].isin(chosen_countries)]

# Best value food per country, among the chosen foods
best = lat.sort_values("smart_score", ascending=False).drop_duplicates("iso3")


# Color per country: Guatemala blue, others from the list, gray when more than 8
def country_colors(countries):
    others = sorted(c for c in countries if c != "Guatemala")
    colors = {}
    for i, c in enumerate(others):
        colors[c] = OTHER_COLORS[i] if len(others) <= len(OTHER_COLORS) else GRAY
    colors["Guatemala"] = BLUE
    return colors


# ---------------------------------------------------------------------------
# STEP 5: Header + tabs
# ---------------------------------------------------------------------------
st.title("Food value and malnutrition in Latin America")
st.caption(f"Showing: **{filter_label}** · "
           f"{'all foods' if len(chosen_foods) == len(all_foods) else ', '.join(chosen_foods)}")

tab_latam, tab_gtm, tab_trends, tab_about = st.tabs(
    ["🌎 Latin America", "🇬🇹 Guatemala story", "📈 Trends", "ℹ️ About the data"]
)


# ===========================================================================
# TAB 1: LATIN AMERICA
# ===========================================================================
with tab_latam:

    # ---- 1a) Headline numbers -------------------------------------------
    if len(ov) == 1:
        row = ov.iloc[0]
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Child stunting", f"{row['stunting_pct']:.1f}%",
                  f"{row['stunting_pct'] - latam_avg_stunting:+.1f} pts vs LatAm avg", delta_color="inverse")
        c2.metric("GDP per person", f"${row['gdp_per_capita_usd']:,.0f}", f"{row['gdp_year']:.0f}", delta_color="off")
        if pd.notna(row["kcal_per_capita_day"]):
            c3.metric("Food supply per person", f"{row['kcal_per_capita_day']:,.0f} kcal/day", f"{row['kcal_year']:.0f}", delta_color="off")
        else:
            c3.metric("Food supply per person", "no data")
        if len(best) > 0:
            c4.metric("Best value food", best.iloc[0]["commodity"],
                      f"${best.iloc[0]['usd_per_1000_kcal']:.2f} per 1,000 kcal", delta_color="off")
        else:
            c4.metric("Best value food", "no price data")
        if row["stunting_is_stale"]:
            st.caption(f"⚠️ The latest stunting number for {row['country']} is from {row['stunting_year']:.0f}.")
    else:
        worst = ov.sort_values("stunting_pct", ascending=False).iloc[0]
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Countries", f"{len(ov)}", f"{best['iso3'].nunique()} with price data", delta_color="off")
        c2.metric("Average child stunting", f"{ov['stunting_pct'].mean():.1f}%")
        c3.metric("Highest stunting", f"{worst['stunting_pct']:.1f}%", worst["country"], delta_color="off")
        if len(best) > 0:
            cheapest = lat.sort_values("usd_per_1000_kcal").iloc[0]
            c4.metric("Cheapest 1,000 kcal", f"${cheapest['usd_per_1000_kcal']:.2f}",
                      f"{cheapest['commodity']}, {cheapest['country']}", delta_color="off")
        else:
            c4.metric("Cheapest 1,000 kcal", "no price data")

    # ---- 1b) Map of stunting + ranking of best smart score ---------------
    left, right = st.columns([3, 2])

    with left:
        fig = px.choropleth(
            ov,
            locations="iso3",
            color="stunting_pct",
            hover_name="country",
            hover_data={"iso3": False, "stunting_pct": ":.1f", "stunting_year": True},
            color_continuous_scale=["#e3effc", "#86b8f0", "#257de0", "#0b3d7a"],   # one hue, light -> dark
            range_color=(0, overview["stunting_pct"].max()),                        # same scale whatever the filter
            labels={"stunting_pct": "Stunting %", "stunting_year": "Year"},
        )
        fig.update_geos(fitbounds="locations", visible=False, showcountries=True, countrycolor="#dddddd",
                        showland=True, landcolor="#f4f4f4")
        fig.update_traces(marker_line_color="white", marker_line_width=0.8)
        fig.update_layout(**CHART_LAYOUT, height=520, title="Children under 5 who are stunted (%)",
                          coloraxis_colorbar=dict(title="%", thickness=12))
        st.plotly_chart(fig, width="stretch")

    with right:
        if len(best) == 0:
            st.info("No price data for this selection.")
        else:
            rank_df = best.sort_values("smart_score")
            rank_df["label"] = rank_df["country"] + "  ·  " + rank_df["commodity"]
            fig = go.Figure(go.Bar(
                x=rank_df["smart_score"], y=rank_df["label"], orientation="h",
                marker_color=[PRICE_TYPE_COLORS[p] for p in rank_df["price_type"]], marker_line_width=0,
                customdata=rank_df[["usd_per_1000_kcal", "price_type"]],
                hovertemplate="%{y}<br>Smart score %{x:.2f}<br>$%{customdata[0]:.2f} per 1,000 kcal<br>%{customdata[1]} prices<extra></extra>",
            ))
            fig.update_layout(**CHART_LAYOUT, height=520, title="Best value food per country (smart score)",
                              xaxis=dict(gridcolor="#eeeeee", title="days of needs per USD"), bargap=0.25)
            st.plotly_chart(fig, width="stretch")
            st.caption("Blue = retail prices, orange = wholesale (used when a country has no recent retail prices). "
                       "Brazil, Chile, Cuba and Uruguay have no WFP price data.")

    # ---- 1c) Best value foods for the selection --------------------------
    if len(lat) > 0:
        foods = lat.sort_values("smart_score", ascending=False).head(25).sort_values("smart_score")
        foods["label"] = foods["commodity"] + "  ·  " + foods["country"]
        fig = px.bar(
            foods, x="smart_score", y="label", orientation="h", color="price_type",
            color_discrete_map=PRICE_TYPE_COLORS,
            hover_data={"usd_per_kg": ":.2f", "usd_per_1000_kcal": ":.2f", "months_of_data": True, "price_type": False, "label": False},
            labels={"smart_score": "Smart score", "label": "", "usd_per_kg": "USD per kg",
                    "usd_per_1000_kcal": "USD per 1,000 kcal", "months_of_data": "Months of data",
                    "price_type": "Price type"},
        )
        fig.update_layout(**CHART_LAYOUT, height=max(300, 26 * len(foods) + 80),
                          title=f"Top {len(foods)} best value foods: {filter_label} (last 12 months with prices)",
                          xaxis=dict(gridcolor="#eeeeee"), legend=dict(orientation="h", y=-0.1))
        st.plotly_chart(fig, width="stretch")

    # ---- 1d) The tables ---------------------------------------------------
    st.subheader("Countries")
    table = ov[["iso3", "country", "stunting_pct", "stunting_year", "gdp_per_capita_usd", "kcal_per_capita_day"]].merge(
        best[["iso3", "commodity", "smart_score", "usd_per_1000_kcal", "price_type", "last_month"]], on="iso3", how="left"
    ).drop(columns="iso3").sort_values("stunting_pct", ascending=False)
    table["last_month"] = table["last_month"].dt.strftime("%b %Y")
    st.dataframe(
        table, hide_index=True, width="stretch",
        column_config={
            "country": "Country",
            "stunting_pct": st.column_config.NumberColumn("Stunting %", format="%.1f"),
            "stunting_year": st.column_config.NumberColumn("Year", format="%d"),
            "gdp_per_capita_usd": st.column_config.NumberColumn("GDP per person (USD)", format="$%,.0f"),
            "kcal_per_capita_day": st.column_config.NumberColumn("kcal / person / day", format="%,.0f"),
            "commodity": "Best value food",
            "smart_score": st.column_config.NumberColumn("Smart score", format="%.2f"),
            "usd_per_1000_kcal": st.column_config.NumberColumn("USD per 1,000 kcal", format="$%.2f"),
            "price_type": "Price type",
            "last_month": "Latest price",
        },
    )

    st.subheader("All foods")
    st.dataframe(
        lat.sort_values(["country", "rank_in_country"])[[
            "country", "rank_in_country", "commodity", "food_group", "price_type",
            "usd_per_kg", "usd_per_1000_kcal", "protein_g_per_usd", "iron_mg_per_usd", "smart_score",
        ]],
        hide_index=True, width="stretch",
        column_config={
            "country": "Country", "rank_in_country": "Rank", "commodity": "Food", "food_group": "Food group",
            "price_type": "Price type",
            "usd_per_kg": st.column_config.NumberColumn("USD per kg", format="$%.2f"),
            "usd_per_1000_kcal": st.column_config.NumberColumn("USD per 1,000 kcal", format="$%.2f"),
            "protein_g_per_usd": st.column_config.NumberColumn("Protein g per USD", format="%.0f"),
            "iron_mg_per_usd": st.column_config.NumberColumn("Iron mg per USD", format="%.1f"),
            "smart_score": st.column_config.NumberColumn("Smart score", format="%.2f"),
        },
    )


# ===========================================================================
# TAB 2: GUATEMALA STORY
# Guatemala is always the star here. The Foods filter applies to its foods,
# and the Countries filter picks who Guatemala is compared with.
# ===========================================================================
with tab_gtm:
    gtm = overview[overview["iso3"] == "GTM"].iloc[0]
    gtm_all_foods = latest[latest["iso3"] == "GTM"].sort_values("rank_in_country")
    gtm_foods = gtm_all_foods[gtm_all_foods["food_group"].isin(chosen_foods)]
    top_food = gtm_all_foods.iloc[0]
    stunting_rank = int((overview["stunting_pct"] > gtm["stunting_pct"]).sum()) + 1
    compare = ov[ov["iso3"] != "GTM"]

    st.header("Guatemala: cheap calories, hungry children")
    st.markdown(
        f"Almost **half of Guatemalan children under 5 ({gtm['stunting_pct']:.0f}%) are stunted**, "
        f"{'the highest rate' if stunting_rank == 1 else f'the #{stunting_rank} highest rate'} in Latin America and about "
        f"{gtm['stunting_pct'] / latam_avg_stunting:.1f}x the regional average. "
        f"Yet energy is cheap: **{top_food['commodity'].lower()} gives 1,000 kcal for "
        f"${top_food['usd_per_1000_kcal']:.2f}**, and the country has "
        f"{gtm['kcal_per_capita_day']:,.0f} kcal per person per day. "
        "The problem is not calories, it's what's in them: protein and iron cost far more."
    )
    if 0 < len(compare) < len(overview) - 1:
        st.caption(f"Compared with: {', '.join(compare['country'])} (change it in the sidebar).")

    compare_avg = compare["stunting_pct"].mean() if len(compare) > 0 else latam_avg_stunting
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Child stunting", f"{gtm['stunting_pct']:.0f}%",
              f"{gtm['stunting_pct'] - compare_avg:+.1f} pts vs compared countries", delta_color="inverse")
    c2.metric("Food supply", f"{gtm['kcal_per_capita_day']:,.0f} kcal/day", f"{gtm['kcal_year']:.0f}", delta_color="off")
    if len(gtm_foods) > 0:
        c3.metric("Best value food", gtm_foods.iloc[0]["commodity"], f"smart score {gtm_foods.iloc[0]['smart_score']:.2f}", delta_color="off")
    else:
        c3.metric("Best value food", "none in filter")
    c4.metric("GDP per person", f"${gtm['gdp_per_capita_usd']:,.0f}", f"{gtm['gdp_year']:.0f}", delta_color="off")

    left, right = st.columns(2)

    # ---- 2a) Stunting over time: Guatemala vs the compared countries -----
    with left:
        stunt = worldbank.dropna(subset=["stunting_pct"])
        fig = go.Figure()
        for country, one in stunt[stunt["country"].isin(compare["country"])].groupby("country"):
            fig.add_trace(go.Scatter(x=one["year"], y=one["stunting_pct"], mode="lines", name=country,
                                     line=dict(color=GRAY, width=1), opacity=0.7, showlegend=False,
                                     hovertemplate=f"{country} " + "%{x}: %{y:.1f}%<extra></extra>"))
        g = stunt[stunt["iso3"] == "GTM"]
        fig.add_trace(go.Scatter(x=g["year"], y=g["stunting_pct"], mode="lines+markers", name="Guatemala",
                                 line=dict(color=BLUE, width=3), marker=dict(size=8),
                                 hovertemplate="Guatemala %{x}: %{y:.1f}%<extra></extra>"))
        fig.update_layout(**CHART_LAYOUT, height=420, title="Child stunting %: Guatemala (blue) vs compared countries (gray)",
                          yaxis=dict(gridcolor="#eeeeee", rangemode="tozero"), showlegend=False)
        st.plotly_chart(fig, width="stretch")

    # ---- 2b) What 1 USD buys, per food ------------------------------------
    with right:
        if len(gtm_foods) == 0:
            st.info("None of the chosen foods have prices in Guatemala.")
        else:
            nut = gtm_foods.sort_values("smart_score")
            nut_long = pd.DataFrame({
                "food": list(nut["commodity"]) * 3,
                "nutrient": ["Energy (kcal)"] * len(nut) + ["Protein"] * len(nut) + ["Iron"] * len(nut),
                "days": list(nut["kcal_per_usd"] / 2000) + list(nut["protein_g_per_usd"] / 50) + list(nut["iron_mg_per_usd"] / 18),
            })
            fig = px.bar(nut_long, x="days", y="food", color="nutrient", barmode="group", orientation="h",
                         color_discrete_map={"Energy (kcal)": BLUE, "Protein": ORANGE, "Iron": "#00b894"},
                         labels={"days": "days of an adult's needs per 1 USD", "food": "", "nutrient": ""},
                         hover_data={"days": ":.2f"})
            fig.update_layout(**CHART_LAYOUT, height=420, title="What 1 USD buys in Guatemala, by nutrient",
                              xaxis=dict(gridcolor="#eeeeee"), legend=dict(orientation="h", y=-0.15))
            st.plotly_chart(fig, width="stretch")

    # ---- 2c) Prices over time (the foods priced in the last 12 months) ----
    g_prices = monthly[(monthly["iso3"] == "GTM") & (monthly["commodity"].isin(gtm_foods["commodity"]))
                       & (monthly["price_type"] == "wholesale")]
    if len(g_prices) > 0:
        food_names = sorted(g_prices["commodity"].unique())
        fig = px.line(g_prices, x="month", y="usd_per_kg", color="commodity",
                      color_discrete_map=dict(zip(food_names, [BLUE] + OTHER_COLORS)),
                      labels={"usd_per_kg": "USD per kg", "month": "", "commodity": ""})
        fig.update_traces(line=dict(width=2), hovertemplate="%{fullData.name}<br>%{x|%b %Y}: $%{y:.2f}/kg<extra></extra>")
        fig.update_layout(**CHART_LAYOUT, height=400, title="Guatemala food prices (wholesale, USD per kg)",
                          yaxis=dict(gridcolor="#eeeeee", rangemode="tozero"), hovermode="x unified",
                          legend=dict(orientation="h", y=-0.15))
        st.plotly_chart(fig, width="stretch")
        st.caption("WFP retail prices for Guatemala stop in Dec 2015, so Guatemala is scored with wholesale prices.")

    # ---- 2d) Ranked table -------------------------------------------------
    st.subheader("Guatemala foods ranked by value (last 12 months)")
    st.dataframe(
        gtm_foods[["rank_in_country", "commodity", "usd_per_kg", "usd_per_1000_kcal", "protein_g_per_usd", "iron_mg_per_usd", "smart_score"]],
        hide_index=True, width="stretch",
        column_config={
            "rank_in_country": "Rank", "commodity": "Food",
            "usd_per_kg": st.column_config.NumberColumn("USD per kg", format="$%.2f"),
            "usd_per_1000_kcal": st.column_config.NumberColumn("USD per 1,000 kcal", format="$%.2f"),
            "protein_g_per_usd": st.column_config.NumberColumn("Protein g per USD", format="%.0f"),
            "iron_mg_per_usd": st.column_config.NumberColumn("Iron mg per USD", format="%.1f"),
            "smart_score": st.column_config.NumberColumn("Smart score", format="%.2f"),
        },
    )


# ===========================================================================
# TAB 3: TRENDS  (one line per chosen country, yearly averages)
# ===========================================================================
with tab_trends:
    st.header(f"Trends: {filter_label}")

    # One price type per country + year: retail if it has any that year, else wholesale
    # (same rule as the smart score, so countries are comparable)
    retail_years = mon[mon["price_type"] == "retail"][["iso3", "year"]].drop_duplicates()
    retail_years["has_retail"] = True
    yearly = mon.merge(retail_years, on=["iso3", "year"], how="left")
    yearly = yearly[(yearly["price_type"] == "retail") | (yearly["has_retail"].isna())]

    yearly = yearly.groupby(["country", "year"], as_index=False).agg(
        smart_score=("smart_score", "mean"),
        usd_per_1000_kcal=("usd_per_1000_kcal", "median"),
        foods=("commodity", "nunique"),
    )

    if len(yearly) == 0:
        st.info("No price data for this selection.")
    else:
        colors = country_colors(yearly["country"].unique())
        if yearly["country"].nunique() > len(OTHER_COLORS) + 1:
            st.caption("More than 8 countries: Guatemala in blue, the others in gray. Pick up to 8 countries in the sidebar to color each one.")
        left, right = st.columns(2)
        with left:
            fig = px.line(yearly, x="year", y="smart_score", color="country", color_discrete_map=colors, markers=True,
                          hover_data={"foods": True}, labels={"smart_score": "Smart score", "year": "", "country": "", "foods": "Foods priced"})
            fig.update_traces(line=dict(width=2), marker=dict(size=6))
            fig.update_layout(**CHART_LAYOUT, height=440, title="Average smart score of the chosen foods (higher = better value)",
                              yaxis=dict(gridcolor="#eeeeee", rangemode="tozero"), legend=dict(orientation="h", y=-0.15))
            st.plotly_chart(fig, width="stretch")
        with right:
            fig = px.line(yearly, x="year", y="usd_per_1000_kcal", color="country", color_discrete_map=colors, markers=True,
                          hover_data={"foods": True}, labels={"usd_per_1000_kcal": "USD per 1,000 kcal", "year": "", "country": "", "foods": "Foods priced"})
            fig.update_traces(line=dict(width=2), marker=dict(size=6))
            fig.update_layout(**CHART_LAYOUT, height=440, title="Median cost of 1,000 kcal (USD)",
                              yaxis=dict(gridcolor="#eeeeee", rangemode="tozero"), legend=dict(orientation="h", y=-0.15))
            st.plotly_chart(fig, width="stretch")

    # Malnutrition indicators over the years
    indicator_names = {
        "stunting_pct": "Stunting %", "wasting_pct": "Wasting %", "underweight_pct": "Underweight %",
        "overweight_pct": "Overweight %", "child_anemia_pct": "Child anemia %",
        "undernourishment_pct": "Undernourishment %", "extreme_poverty_pct": "Extreme poverty %",
    }
    indicator = st.radio("Malnutrition indicator", list(indicator_names), format_func=lambda k: indicator_names[k], horizontal=True)
    ind = wb.dropna(subset=[indicator])
    if len(ind) == 0:
        st.info("No data for this indicator and selection.")
    else:
        colors = country_colors(ind["country"].unique())
        fig = px.line(ind.sort_values("year"), x="year", y=indicator, color="country", color_discrete_map=colors, markers=True,
                      labels={indicator: indicator_names[indicator], "year": "", "country": ""})
        fig.update_traces(line=dict(width=2), marker=dict(size=6))
        fig.update_layout(**CHART_LAYOUT, height=440, title=f"{indicator_names[indicator]} by year",
                          yaxis=dict(gridcolor="#eeeeee", rangemode="tozero"), legend=dict(orientation="h", y=-0.15))
        st.plotly_chart(fig, width="stretch")

    st.subheader("Yearly values")
    st.dataframe(
        yearly.sort_values(["country", "year"]), hide_index=True, width="stretch",
        column_config={
            "country": "Country", "year": st.column_config.NumberColumn("Year", format="%d"),
            "smart_score": st.column_config.NumberColumn("Avg smart score", format="%.2f"),
            "usd_per_1000_kcal": st.column_config.NumberColumn("Median USD per 1,000 kcal", format="$%.2f"),
            "foods": "Foods priced",
        },
    )


# ===========================================================================
# TAB 4: ABOUT THE DATA
# ===========================================================================
with tab_about:
    st.header("About the data")
    st.markdown(
        """
**Sources**
- **WFP / HDX**: market food prices per country (local currency, converted to USD per kg)
- **World Bank**: child stunting, wasting, anemia, GDP per person, exchange rates
- **FAOSTAT**: food balance sheets (kcal and protein available per person per day)
- **USDA FoodData Central**: nutrients per 100 g of each food

**The smart score**

For each food, country and month:

1. nutrient per USD = nutrient per kg ÷ median market price in USD per kg
2. share of daily need = nutrient per USD ÷ adult daily need (2,000 kcal, 50 g protein, 18 mg iron)
3. **smart score = average of the three shares**

A smart score of 3 means 1 US dollar buys, on average, 3 days of an adult's energy, protein and iron needs.

**Pipeline**

Python extracts → Google Cloud Storage (data lake) → BigQuery → dbt models → this dashboard.
It runs every night at 00:00 Guatemala time on Cloud Run.

**Caveats**
- Retail prices are used when a country has any in its last 12 months; otherwise wholesale prices (marked in the charts).
- Venezuela and Cuba official exchange rates are unreliable, so only prices that WFP itself converted to USD are kept (for Venezuela that means Aug 2022 onward).
- Some stunting figures are old (the year is shown next to each one).
        """
    )
