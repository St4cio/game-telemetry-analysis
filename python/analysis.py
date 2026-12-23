"""
analysis.py
-----------
Compute gaming-telemetry KPIs from the simulated event dataset and render a
4-panel dashboard plus summary CSVs.

Metrics:
    - Retention curves: D1 / D7 / D30 (% of players returning N days after
      their install day)
    - DAU (daily active users) over time
    - Conversion funnel: install -> session_start -> level_complete -> purchase
      with stage-over-stage drop-off
    - Monetization: % paying users, ARPU, ARPPU

Inputs:
    data/game_telemetry.csv
Outputs:
    dashboard/retention_dashboard.png
    dashboard/retention_summary.csv
    dashboard/funnel_summary.csv
    dashboard/kpi_summary.csv
"""

import os
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter, MaxNLocator

# ----------------------------------------------------------------------------
# Palette (validated light-mode categorical slots + blue ordinal ramp)
# ----------------------------------------------------------------------------
C_BLUE   = "#257de0"   # slot 1
C_ORANGE = "#f47230"   # slot 2
C_AQUA   = "#00b894"   # slot 3
C_GREEN  = "#008a17"   # slot 6
INK      = "#191919"   # primary text
INK2     = "#666666"   # secondary text
GRID     = "#e7e7e7"
BASELINE = "#c2c2c2"
# Ordinal blue ramp for the funnel (light->dark, >= step 250).
FUNNEL_COLORS = ["#84b9f3", "#6aabf1", "#519ced", "#2370cd", "#0f4a96"]

RETENTION_DAYS = [1, 3, 7, 14, 30]

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_PATH = os.path.join(BASE, "data", "game_telemetry.csv")
DASH_DIR = os.path.join(BASE, "dashboard")
os.makedirs(DASH_DIR, exist_ok=True)


# ----------------------------------------------------------------------------
# Load
# ----------------------------------------------------------------------------
df = pd.read_csv(DATA_PATH, parse_dates=["event_timestamp"])
df["event_date"] = df["event_timestamp"].dt.normalize()

# Each player's install day (date only).
install_day = (
    df.loc[df["event_type"] == "install", ["player_id", "event_date"]]
    .rename(columns={"event_date": "install_date"})
    .drop_duplicates("player_id")
)
df = df.merge(install_day, on="player_id", how="left")
df["days_since_install"] = (df["event_date"] - df["install_date"]).dt.days

total_players = df["player_id"].nunique()


# ----------------------------------------------------------------------------
# 1. Retention curves (classic "return on day N" retention)
# ----------------------------------------------------------------------------
# A player is "active" on day d if they have any session_start that day.
active = df[df["event_type"] == "session_start"][
    ["player_id", "days_since_install"]].drop_duplicates()

# Only count players who had the OPPORTUNITY to return on day N: their install
# must be at least N days before the end of the observation window.
window_end = df["event_date"].max()
elig = install_day.copy()
elig["days_observed"] = (window_end - elig["install_date"]).dt.days

retention_rows = []
for n in RETENTION_DAYS:
    eligible_players = set(elig.loc[elig["days_observed"] >= n, "player_id"])
    if not eligible_players:
        retention_rows.append({"day": n, "retention_pct": np.nan,
                               "returned": 0, "eligible": 0})
        continue
    returned = active[(active["days_since_install"] == n) &
                      (active["player_id"].isin(eligible_players))][
        "player_id"].nunique()
    pct = 100.0 * returned / len(eligible_players)
    retention_rows.append({"day": n, "retention_pct": round(pct, 2),
                           "returned": returned,
                           "eligible": len(eligible_players)})

retention = pd.DataFrame(retention_rows)
ret_lookup = retention.set_index("day")["retention_pct"].to_dict()
D1, D7, D30 = ret_lookup[1], ret_lookup[7], ret_lookup[30]


# ----------------------------------------------------------------------------
# 2. DAU over time
# ----------------------------------------------------------------------------
dau = (df[df["event_type"] == "session_start"]
       .groupby("event_date")["player_id"].nunique()
       .rename("dau").reset_index())


# ----------------------------------------------------------------------------
# 3. Conversion / progression funnel
# ----------------------------------------------------------------------------
# A depth-based progression funnel tells a far more useful story than a bare
# event-presence funnel (where every installer trivially has a first session).
# Stages: installed -> completed level 1 -> reached level 5 -> reached level 10
# -> made a purchase. Each stage is the set of players who got at least that
# far, so drop-off between stages is the real early-game churn.
installers = set(df.loc[df["event_type"] == "install", "player_id"])
completes = df[df["event_type"] == "level_complete"]
max_level = completes.groupby("player_id")["level"].max()

reached_l1 = set(max_level[max_level >= 1].index)
reached_l5 = set(max_level[max_level >= 5].index)
reached_l10 = set(max_level[max_level >= 10].index)
purchasers = set(df.loc[df["event_type"] == "purchase", "player_id"])

funnel_stages = [
    ("Installed", len(installers)),
    ("Completed level 1", len(reached_l1)),
    ("Reached level 5", len(reached_l5)),
    ("Reached level 10", len(reached_l10)),
    ("Made a purchase", len(purchasers)),
]
funnel = pd.DataFrame(funnel_stages, columns=["stage", "players"])
funnel["pct_of_install"] = (100.0 * funnel["players"] /
                            funnel["players"].iloc[0]).round(2)
# Step-over-step conversion and drop-off.
funnel["step_conv_pct"] = (100.0 * funnel["players"] /
                           funnel["players"].shift(1)).round(2)
funnel["dropoff_pct"] = (100.0 - funnel["step_conv_pct"]).round(2)
funnel.loc[0, ["step_conv_pct", "dropoff_pct"]] = [100.0, 0.0]


# ----------------------------------------------------------------------------
# 4. Monetization KPIs
# ----------------------------------------------------------------------------
purchases = df[df["event_type"] == "purchase"]
total_revenue = float(purchases["revenue"].sum())
paying_players = purchases["player_id"].nunique()
pct_paying = 100.0 * paying_players / total_players
arpu = total_revenue / total_players
arppu = total_revenue / paying_players if paying_players else 0.0
transactions = len(purchases)
avg_txn = total_revenue / transactions if transactions else 0.0

kpi = pd.DataFrame([
    ("Total players", total_players),
    ("Paying players", paying_players),
    ("% paying", round(pct_paying, 2)),
    ("Total revenue (USD)", round(total_revenue, 2)),
    ("Transactions", transactions),
    ("ARPU (USD)", round(arpu, 4)),
    ("ARPPU (USD)", round(arppu, 2)),
    ("Avg transaction (USD)", round(avg_txn, 2)),
    ("D1 retention %", D1),
    ("D7 retention %", D7),
    ("D30 retention %", D30),
], columns=["metric", "value"])


# ----------------------------------------------------------------------------
# Export summary CSVs
# ----------------------------------------------------------------------------
retention.to_csv(os.path.join(DASH_DIR, "retention_summary.csv"), index=False)
funnel.to_csv(os.path.join(DASH_DIR, "funnel_summary.csv"), index=False)
kpi.to_csv(os.path.join(DASH_DIR, "kpi_summary.csv"), index=False)


# ----------------------------------------------------------------------------
# Dashboard (4 panels)
# ----------------------------------------------------------------------------
plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 10,
    "axes.edgecolor": BASELINE,
    "axes.linewidth": 0.8,
    "text.color": INK,
    "axes.labelcolor": INK,
    "xtick.color": INK2,
    "ytick.color": INK2,
    "figure.dpi": 110,
})

fig, axes = plt.subplots(2, 2, figsize=(14, 9))
fig.suptitle("Mobile Game Telemetry — Player Retention, Engagement & Monetization",
             fontsize=16, fontweight="bold", y=0.985)
fig.text(0.5, 0.945,
         f"Simulated dataset · {total_players} players · "
         f"{df['event_date'].min():%b %d} – {df['event_date'].max():%b %d, %Y} "
         f"· {len(df):,} events",
         ha="center", fontsize=10, color=INK2)


def style(ax):
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", color=GRID, linewidth=0.8, zorder=0)
    ax.set_axisbelow(True)


# --- Panel 1: Retention curve ---
ax = axes[0, 0]
style(ax)
r = retention.dropna(subset=["retention_pct"])
ax.plot(r["day"], r["retention_pct"], color=C_BLUE, linewidth=2,
        marker="o", markersize=7, zorder=3)
for _, row in r.iterrows():
    ax.annotate(f"{row['retention_pct']:.1f}%",
                (row["day"], row["retention_pct"]),
                textcoords="offset points", xytext=(0, 9),
                ha="center", fontsize=9, fontweight="bold", color=INK)
ax.set_title("Player retention curve (return on day N)",
             fontsize=12, fontweight="bold", loc="left", pad=10)
ax.set_xlabel("Days since install")
ax.set_ylabel("Players returning (%)")
ax.set_xticks(RETENTION_DAYS)
ax.set_ylim(0, max(r["retention_pct"]) * 1.25)
ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.0f}%"))


# --- Panel 2: DAU over time ---
ax = axes[0, 1]
style(ax)
ax.fill_between(dau["event_date"], dau["dau"], color=C_BLUE, alpha=0.15,
                zorder=2)
ax.plot(dau["event_date"], dau["dau"], color=C_BLUE, linewidth=1.8, zorder=3)
ax.set_title("Daily active users (DAU)", fontsize=12, fontweight="bold",
             loc="left", pad=10)
ax.set_xlabel("Date")
ax.set_ylabel("Unique active players")
ax.yaxis.set_major_locator(MaxNLocator(integer=True))
for label in ax.get_xticklabels():
    label.set_rotation(30)
    label.set_ha("right")


# --- Panel 3: Conversion funnel ---
ax = axes[1, 0]
style(ax)
ax.grid(axis="y", visible=False)
ax.grid(axis="x", color=GRID, linewidth=0.8, zorder=0)
y_pos = np.arange(len(funnel))[::-1]
bars = ax.barh(y_pos, funnel["players"], color=FUNNEL_COLORS, zorder=3,
               height=0.62)
ax.set_yticks(y_pos)
ax.set_yticklabels(funnel["stage"])
ax.set_title("Progression funnel: install → level depth → purchase",
             fontsize=12, fontweight="bold", loc="left", pad=10)
ax.set_xlabel("Players reaching stage")
ax.set_xlim(0, funnel["players"].max() * 1.18)
for i, (_, row) in enumerate(funnel.iterrows()):
    yb = y_pos[i]
    label = f"{int(row['players'])}  ({row['pct_of_install']:.1f}%)"
    ax.text(row["players"] + funnel["players"].max() * 0.015, yb, label,
            va="center", ha="left", fontsize=9, fontweight="bold", color=INK)
    if i > 0:
        ax.text(row["players"] + funnel["players"].max() * 0.015, yb - 0.30,
                f"↓ {row['dropoff_pct']:.1f}% drop", va="center", ha="left",
                fontsize=8, color=C_ORANGE)


# --- Panel 4: Monetization KPI tiles ---
ax = axes[1, 1]
ax.axis("off")
ax.set_title("Monetization snapshot", fontsize=12, fontweight="bold",
             loc="left", pad=10)
tiles = [
    ("% Paying users", f"{pct_paying:.1f}%", C_AQUA),
    ("ARPU", f"${arpu:,.2f}", C_BLUE),
    ("ARPPU", f"${arppu:,.2f}", C_GREEN),
    ("Total revenue", f"${total_revenue:,.0f}", C_ORANGE),
]
positions = [(0.02, 0.52), (0.52, 0.52), (0.02, 0.04), (0.52, 0.04)]
for (label, value, color), (x, y) in zip(tiles, positions):
    ax.add_patch(plt.Rectangle((x, y), 0.46, 0.40, transform=ax.transAxes,
                               facecolor=color, alpha=0.10,
                               edgecolor=color, linewidth=1.4,
                               zorder=1, clip_on=False))
    ax.text(x + 0.03, y + 0.30, label, transform=ax.transAxes,
            fontsize=10.5, color=INK2, fontweight="bold")
    ax.text(x + 0.03, y + 0.10, value, transform=ax.transAxes,
            fontsize=23, color=color, fontweight="bold")
ax.text(0.02, -0.07,
        f"{paying_players} of {total_players} players paid · "
        f"{transactions} transactions · avg ${avg_txn:.2f}",
        transform=ax.transAxes, fontsize=9, color=INK2)

plt.tight_layout(rect=[0, 0, 1, 0.93])
out_png = os.path.join(DASH_DIR, "retention_dashboard.png")
fig.savefig(out_png, bbox_inches="tight", facecolor="white")
plt.close(fig)


# ----------------------------------------------------------------------------
# Console report (used to fill the README findings table)
# ----------------------------------------------------------------------------
print("=" * 60)
print("GAME TELEMETRY ANALYSIS — KEY METRICS")
print("=" * 60)
print(f"Total players            : {total_players}")
print(f"Total events             : {len(df):,}")
print(f"Observation window       : {df['event_date'].min():%Y-%m-%d} "
      f"to {df['event_date'].max():%Y-%m-%d}")
print("-" * 60)
print("RETENTION (return on day N)")
for _, row in retention.iterrows():
    val = "n/a" if pd.isna(row["retention_pct"]) else f"{row['retention_pct']:.1f}%"
    print(f"  D{int(row['day']):<3}: {val:>7}  "
          f"({int(row['returned'])}/{int(row['eligible'])} eligible)")
print("-" * 60)
print("FUNNEL")
for _, row in funnel.iterrows():
    print(f"  {row['stage']:<16}: {int(row['players']):>4} players "
          f"({row['pct_of_install']:.1f}% of install, "
          f"step conv {row['step_conv_pct']:.1f}%)")
print("-" * 60)
print("MONETIZATION")
print(f"  % paying users         : {pct_paying:.2f}%")
print(f"  ARPU                   : ${arpu:.4f}")
print(f"  ARPPU                  : ${arppu:.2f}")
print(f"  Total revenue          : ${total_revenue:,.2f}")
print(f"  Transactions           : {transactions}")
print("=" * 60)
print(f"Dashboard : {out_png}")
print(f"CSVs      : retention_summary.csv, funnel_summary.csv, kpi_summary.csv")
