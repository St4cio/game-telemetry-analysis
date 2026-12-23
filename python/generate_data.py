"""
generate_data.py
----------------
Generate a realistic SIMULATED mobile-game telemetry dataset.

Event-based schema (one row per event):
    player_id, event_timestamp, event_type, session_id, level, platform,
    country, revenue

Modeled behavior:
    - Players install on random days across a 60-day window.
    - Most players churn early (retention decays by day since install).
    - A small share are "whales" who spend repeatedly; most spend nothing.
    - Each active day a player plays 1-3 sessions; sessions contain level
      starts/completes; purchases happen inside sessions for payers.

Output:
    data/game_telemetry.csv

RNG is seeded for full reproducibility.
"""

import os
import numpy as np
import pandas as pd

SEED = 42
rng = np.random.default_rng(SEED)

# ----------------------------------------------------------------------------
# Config
# ----------------------------------------------------------------------------
N_PLAYERS = 650
WINDOW_DAYS = 60
START_DATE = pd.Timestamp("2026-01-01")

PLATFORMS = ["iOS", "Android", "PC"]
PLATFORM_WEIGHTS = [0.42, 0.45, 0.13]

COUNTRIES = ["US", "BR", "DE", "JP", "GB", "IN", "KR", "MX", "FR", "CA"]
COUNTRY_WEIGHTS = [0.28, 0.12, 0.09, 0.11, 0.07, 0.10, 0.08, 0.06, 0.05, 0.04]

# Probability a player who installed is still active on day d since install.
# Classic sharp early drop-off, long tail for committed players.
def retention_prob(day_since_install: int) -> float:
    # ~0.40 at D1, ~0.18 at D7, ~0.07 at D30, floored small tail.
    base = 0.62 * np.exp(-day_since_install / 9.0)
    return float(np.clip(base, 0.02, 0.95))

# Purchase price points (USD) with weights toward smaller packs.
PRICE_POINTS = np.array([0.99, 1.99, 4.99, 9.99, 19.99, 49.99, 99.99])
PRICE_WEIGHTS = np.array([0.30, 0.22, 0.18, 0.14, 0.09, 0.05, 0.02])
PRICE_WEIGHTS = PRICE_WEIGHTS / PRICE_WEIGHTS.sum()

rows = []


def add_event(player_id, ts, event_type, session_id=None, level=None,
              platform=None, country=None, revenue=None):
    rows.append({
        "player_id": player_id,
        "event_timestamp": ts,
        "event_type": event_type,
        "session_id": session_id,
        "level": level,
        "platform": platform,
        "country": country,
        "revenue": revenue,
    })


for pid in range(1, N_PLAYERS + 1):
    player_id = f"P{pid:05d}"
    platform = rng.choice(PLATFORMS, p=PLATFORM_WEIGHTS)
    country = rng.choice(COUNTRIES, p=COUNTRY_WEIGHTS)

    # Whale / payer archetype. ~8% ever pay; of those a few are whales.
    is_payer = rng.random() < 0.08
    is_whale = is_payer and (rng.random() < 0.18)
    spend_propensity = 0.0
    if is_whale:
        spend_propensity = rng.uniform(0.35, 0.60)   # buys often when active
    elif is_payer:
        spend_propensity = rng.uniform(0.04, 0.12)

    # Install day: bias installs toward the earlier part of the window so
    # most players have a chance to accumulate a D30 window.
    install_day = int(rng.integers(0, WINDOW_DAYS))
    install_date = START_DATE + pd.Timedelta(days=install_day)
    # Install happens at a random time of day.
    install_ts = install_date + pd.Timedelta(
        minutes=int(rng.integers(0, 24 * 60)))
    add_event(player_id, install_ts, "install",
              platform=platform, country=country)

    level = 1
    session_counter = 0

    # Walk each day since install; player may be active or not.
    for d in range(0, WINDOW_DAYS - install_day + 1):
        day_date = install_date + pd.Timedelta(days=d)
        # Day 0 (install day): player always plays at least one session.
        if d == 0:
            active = True
        else:
            active = rng.random() < retention_prob(d)
        if not active:
            continue

        n_sessions = int(rng.integers(1, 4))  # 1-3 sessions this day
        for _ in range(n_sessions):
            session_counter += 1
            session_id = f"{player_id}-S{session_counter:03d}"
            # Session starts at a random minute in the day.
            s_start = day_date + pd.Timedelta(
                minutes=int(rng.integers(0, 24 * 60)))
            add_event(player_id, s_start, "session_start", session_id,
                      platform=platform, country=country)

            # Number of level attempts this session.
            n_levels = int(rng.integers(1, 5))
            cursor = s_start
            for _ in range(n_levels):
                cursor = cursor + pd.Timedelta(
                    seconds=int(rng.integers(30, 300)))
                add_event(player_id, cursor, "level_start", session_id,
                          level=level, platform=platform, country=country)
                # Level completion gets harder as levels rise.
                complete_p = float(np.clip(0.85 - level * 0.01, 0.35, 0.85))
                if rng.random() < complete_p:
                    cursor = cursor + pd.Timedelta(
                        seconds=int(rng.integers(20, 240)))
                    add_event(player_id, cursor, "level_complete", session_id,
                              level=level, platform=platform, country=country)
                    level += 1
                    # Chance of a purchase after progressing.
                    if rng.random() < spend_propensity:
                        rev = float(rng.choice(PRICE_POINTS, p=PRICE_WEIGHTS))
                        cursor = cursor + pd.Timedelta(
                            seconds=int(rng.integers(5, 60)))
                        add_event(player_id, cursor, "purchase", session_id,
                                  level=level, platform=platform,
                                  country=country, revenue=rev)

            s_end = cursor + pd.Timedelta(seconds=int(rng.integers(10, 120)))
            add_event(player_id, s_end, "session_end", session_id,
                      platform=platform, country=country)


df = pd.DataFrame(rows)
df = df.sort_values(["event_timestamp", "player_id"]).reset_index(drop=True)

# Format timestamp as ISO string for a clean CSV.
df["event_timestamp"] = df["event_timestamp"].dt.strftime("%Y-%m-%d %H:%M:%S")
df["revenue"] = df["revenue"].round(2)

OUT_DIR = os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "data")
os.makedirs(OUT_DIR, exist_ok=True)
out_path = os.path.join(OUT_DIR, "game_telemetry.csv")
df.to_csv(out_path, index=False)

print(f"Wrote {len(df):,} rows for {df['player_id'].nunique():,} players")
print(f"Date span: {df['event_timestamp'].min()} -> {df['event_timestamp'].max()}")
print("Event type counts:")
print(df["event_type"].value_counts().to_string())
print(f"Saved: {out_path}")
