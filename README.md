# 🎮 Game Telemetry Analysis — Retention, Funnels & Monetization

**Analyzing event-based mobile-game telemetry to measure player retention, engagement, and monetization** — the exact metrics live-service game studios (Riot, Activision, Blizzard) use to understand their players.

**Tech stack:** Python · pandas · NumPy · matplotlib · SQL

---

## Business problem

In free-to-play games, the business lives and dies by three questions:

1. **Do players come back?** (retention) — acquisition spend is wasted if players churn on day one.
2. **Where do players drop off?** (funnels) — early-game friction kills lifetime value before monetization ever has a chance.
3. **Who pays, and how much?** (monetization) — a tiny share of "whale" players typically drive the majority of revenue.

This project takes raw, event-level game telemetry — the same shape of data a studio's client/server pipeline emits — and turns it into the retention curves, DAU trend, conversion funnel, and ARPU/ARPPU figures a product or data analyst would put in front of a game team.

## What this project does

- **Simulates** a realistic event-based telemetry dataset (install, session, level, purchase events) for 650 players over 60 days, with churn, level progression, and a small whale-spending cohort modeled in.
- **Computes** the core live-service KPIs in pandas:
  - **Retention curves** — D1 / D7 / D30 return rates (with correct eligibility windowing so day-N retention only counts players who had the chance to return by day N).
  - **DAU** — daily active users over time.
  - **Progression funnel** — install → level depth → purchase, with stage-over-stage drop-off.
  - **Monetization** — % paying users, ARPU (revenue per user), ARPPU (revenue per paying user).
- **Renders** a single 4-panel dashboard PNG and exports tidy summary CSVs for downstream BI tools.
- Provides the **same metrics in SQL** (`sql/metrics.sql`) for a warehouse workflow.

## Key findings

*(Numbers below are the actual output of `python/analysis.py` on the seeded dataset — reproducible with seed 42.)*

| Metric | Value | Read |
|---|---|---|
| Total players | 650 | Sample size over a 60-day window |
| Total events | 46,160 | Event-level granularity |
| **D1 retention** | **53.5%** | Just over half return the day after install |
| **D7 retention** | **30.7%** | Roughly one in three still active after a week |
| **D30 retention** | **2.4%** | A small committed core survives to day 30 |
| % paying users | 6.3% | 41 of 650 players ever spent — typical F2P conversion |
| ARPU | $1.27 | Revenue averaged across *all* players |
| ARPPU | $20.16 | Revenue averaged across *paying* players only |
| Total revenue | $826.70 | Across 130 transactions (avg $6.36) |

**Takeaways a game team would act on:**
- Retention decays steeply (53.5% → 30.7% → 2.4% across D1/D7/D30), so the highest-leverage fix is **early-game engagement** — the first week is where most players are lost.
- The progression funnel shows players move through early levels easily (100% → 97.2% → 88.5% reaching level 10) but the real cliff is **conversion to first purchase (6.3%)**, so monetization is the binding constraint, not onboarding.
- ARPPU ($20.16) sitting ~16× ARPU ($1.27) confirms a **concentrated-spender ("whale") revenue model** — revenue strategy should protect and grow the paying cohort, not just widen the top of the funnel.

## Dashboard

![Game telemetry dashboard: retention curve, DAU, progression funnel, and monetization snapshot](dashboard/retention_dashboard.png)

## How to run

```bash
# 1. Install dependencies
pip install pandas numpy matplotlib

# 2. Generate the simulated telemetry dataset (writes data/game_telemetry.csv)
python3 python/generate_data.py

# 3. Run the analysis (writes the dashboard PNG and summary CSVs to dashboard/)
python3 python/analysis.py
```

Both scripts seed the RNG, so the dataset and every metric are fully reproducible.

## Repository structure

```
game-telemetry-analysis/
├── README.md
├── data/
│   └── game_telemetry.csv        # 46,160 event rows, 650 players, 60 days
├── python/
│   ├── generate_data.py          # Simulates the event-based dataset (seeded)
│   └── analysis.py               # Computes KPIs + renders the dashboard
├── sql/
│   └── metrics.sql               # Same KPIs in standard SQL (warehouse workflow)
└── dashboard/
    ├── retention_dashboard.png   # 4-panel dashboard
    ├── retention_summary.csv     # D1/D3/D7/D14/D30 retention
    ├── funnel_summary.csv        # Progression funnel + drop-off
    └── kpi_summary.csv           # Monetization + headline KPIs
```

## Data schema

One row per event:

| Column | Example | Notes |
|---|---|---|
| `player_id` | `P00241` | Stable player identifier |
| `event_timestamp` | `2026-01-01 02:25:00` | Event time |
| `event_type` | `session_start` | install · session_start · level_start · level_complete · purchase · session_end |
| `session_id` | `P00241-S003` | Groups events within a play session |
| `level` | `7` | Current level (level events only) |
| `platform` | `Android` | iOS · Android · PC |
| `country` | `DE` | ISO-style country code |
| `revenue` | `4.99` | USD, purchase events only |

## Notes

- **The data is 100% simulated.** No real player data is used. It is generated programmatically in `python/generate_data.py` and is modeled on well-documented real gaming-telemetry patterns: steep early retention decay, the bulk of players churning in the first week, a small "whale" cohort driving most revenue, and single-digit free-to-play purchase conversion. The point of the project is to demonstrate the **analysis and metric-engineering workflow** on realistically-shaped event data, not to report on any actual title.
- Retention uses a correct **eligibility window** — day-N retention is measured only over players whose install date is at least N days before the end of the observation window, so late installers don't deflate the long-horizon numbers.
- The chart palette is colorblind-safe (validated blue/orange/aqua/green categorical hues plus a single-hue blue sequential ramp for the ordinal funnel).
