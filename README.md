# 🌽 Smart Nutrition: food value and malnutrition in Latin America

**How much nutrition does one US dollar buy, and why are children still malnourished where calories are cheap?**

[![Deploy pipeline](https://github.com/oscar-melendez77/smart-nutrition-gt/actions/workflows/deploy-pipeline.yml/badge.svg)](https://github.com/oscar-melendez77/smart-nutrition-gt/actions/workflows/deploy-pipeline.yml)
[![Deploy dashboard](https://github.com/oscar-melendez77/smart-nutrition-gt/actions/workflows/deploy-dashboard.yml/badge.svg)](https://github.com/oscar-melendez77/smart-nutrition-gt/actions/workflows/deploy-dashboard.yml)

### ▶️ [Try the live dashboard](https://smart-nutrition-dashboard-198121447070.us-central1.run.app)

An end-to-end data engineering and analytics project. Market food prices from 16 countries,
nutrient data, food supply and child-malnutrition statistics are pulled from four public sources,
landed in a data lake, modeled with dbt in BigQuery, and served on a public dashboard.
Everything refreshes by itself every night on Google Cloud, and every `git push` redeploys it.

![Latin America overview](docs/img/dashboard_latam.jpg)

---

## The story: Guatemala

Guatemala has the **highest child stunting rate in Latin America: 46% of children under 5**, about
3.4 times the regional average. Yet calories there are among the cheapest in the region:
**maize gives 1,000 kcal for about $0.15**, and the country has ~2,860 kcal of food per person per day.

The data says the problem is not the amount of food but what is in it. A dollar buys days of energy
in maize, but far less protein and iron, the nutrients that matter most for child growth.

![Guatemala story](docs/img/dashboard_guatemala.jpg)

## The smart score

For every country, food and month:

| Step | Formula |
|---|---|
| Nutrient per US dollar | nutrient per kg ÷ median market price (USD per kg) |
| Share of an adult's daily need | nutrient per USD ÷ daily need (2,000 kcal · 50 g protein · 18 mg iron) |
| **Smart score** | **average of the three shares** |

A smart score of 3 means one dollar buys, on average, three days of an adult's energy, protein and iron needs.
All money values in the project are in **US dollars**.

## Architecture

```mermaid
flowchart LR
    subgraph Sources
        WFP[WFP / HDX<br/>market prices]
        FAO[FAOSTAT<br/>food balance]
        WB[World Bank<br/>malnutrition, GDP, FX]
        USDA[USDA FoodData<br/>nutrients]
    end
    subgraph GCP["Google Cloud"]
        JOB[Cloud Run job<br/>Dagster pipeline]
        GCS[(GCS<br/>data lake)]
        BQ[(BigQuery<br/>raw → staging → marts)]
        DASH[Cloud Run service<br/>Streamlit dashboard]
    end
    SCHED[Cloud Scheduler<br/>00:00 Guatemala] --> JOB
    Sources --> JOB --> GCS --> BQ
    JOB -- dbt build + tests --> BQ
    BQ --> DASH
    GH[GitHub Actions<br/>on push] -- keyless deploy --> JOB
    GH -- keyless deploy --> DASH
```

**How a night works:** Cloud Scheduler starts the pipeline job at midnight. For each source it first
asks *"has anything changed since last time?"* and only downloads what is new. Raw CSVs are kept,
dated, in the GCS lake and loaded untouched into BigQuery. **dbt** then cleans, converts every price to
USD per kg, maps market foods to their nutrients, computes the smart score and runs the dbt tests (uniqueness, not-null, a positive smart score) as a quality gate.
The dashboard reads the final tables directly.

**How a deploy works:** a push to `main` triggers GitHub Actions, which logs in to Google Cloud with
**Workload Identity Federation** (no key files anywhere) and rebuilds only what changed: the pipeline
container, the dashboard container, or both.

## Highlights

- **ELT on GCP:** Python extract → GCS data lake (dated history) → BigQuery raw (all text, never fails on odd values) → dbt staging / intermediate / marts.
- **Change detection:** a check step compares each source's "last modified" signal with saved state, so nights with no new data skip the heavy work.
- **Messy real-world data handled in SQL:** every unit converted to kg ("46 KG", pounds, quintals, arrobas, litres, dozens of eggs), local currencies to USD (WFP's own rate first, World Bank rate as fallback, unreliable rates for Cuba and Venezuela excluded), outlier-resistant median prices, retail with a wholesale fallback per country and month.
- **dbt** models with seeds for configuration (country list, commodity → nutrient mapping) and tests as a quality gate.
- **Dagster** orchestration with retries and a run fails loudly if any source fails.
- **Serverless and cheap:** Cloud Run job + service that scale to zero, running on free credits.
- **CI/CD:** GitHub Actions with keyless Google login and path-based deploys.
- **Dashboard:** one general filter (countries + foods) drives every chart and table: stunting map, best-value foods, Guatemala deep dive, yearly trends, malnutrition indicators.

## Tech stack

`Python` · `SQL` · `Google Cloud Storage` · `BigQuery` · `dbt` · `Dagster` · `Cloud Run` · `Cloud Scheduler` · `Secret Manager` · `Docker` · `Streamlit` · `Plotly` · `GitHub Actions` · `Workload Identity Federation`

## Data sources

| Source | What it gives | Used for |
|---|---|---|
| [WFP food prices](https://data.humdata.org/organization/wfp) (via HDX) | Monthly market prices of staple foods | The "per dollar" part |
| [USDA FoodData Central](https://fdc.nal.usda.gov/) | Nutrients per 100 g | The "nutrition" part |
| [FAOSTAT Food Balance Sheets](https://www.fao.org/faostat/) | kcal and protein available per person per day | Food supply |
| [World Bank](https://data.worldbank.org/) | Stunting, wasting, anemia, GDP per person, exchange rates | Malnutrition and USD conversion |

20 countries are covered. 16 have WFP price data (Brazil, Chile, Cuba and Uruguay don't).

## Repository layout

```
00_check/          stage 0: has a source changed?
01_extract/        stage 1 (E): one script per source
02_load/           stage 2 (L): local CSVs → GCS lake → BigQuery raw
03_transform_dbt/  stage 3 (T): dbt project (staging, intermediate, marts, tests)
04_dashboard/      stage 4: Streamlit dashboard + its Dockerfile
orchestration/     Dagster definitions (the daily job)
cloud/             entry point for the Cloud Run job
config/            country list, commodity mapping, pinned USDA foods (dbt seeds)
.github/workflows/ auto-deploy on push
```

## Docs

- [`PIPELINE_WALKTHROUGH.md`](PIPELINE_WALKTHROUGH.md): every stage explained step by step
- [`03_transform_dbt/README.md`](03_transform_dbt/README.md): the dbt models and the smart score in detail
- [`docs/RUNNING_LOCALLY.md`](docs/RUNNING_LOCALLY.md): run each stage by hand on your PC
- [`GCP_SETUP.md`](GCP_SETUP.md) and [`cloud/README.md`](cloud/README.md): the one-time Google Cloud setup

## Caveats

- Guatemala's WFP retail prices stop in December 2015, so it is scored with wholesale prices (as are Honduras, Colombia, Costa Rica and Paraguay). The dashboard marks these.
- Some stunting figures are several years old; the dashboard shows the year next to each one.
- The smart score uses adult daily needs and three nutrients. It ranks value for money; it is not a diet recommendation.

---

Built by **Oscar J. Melendez** · [Portfolio](https://oscar-melendez77.github.io/portfolio.html) · [LinkedIn](https://linkedin.com/in/josueme91) · [GitHub](https://github.com/oscar-melendez77)
