-- metrics.sql
-- Reference SQL for the same gaming-telemetry KPIs computed in python/analysis.py.
-- Written for a warehouse where the CSV in data/ is loaded into a table `events`
-- with columns: player_id, event_timestamp, event_type, session_id, level,
-- platform, country, revenue.
--
-- Dialect note: written for BigQuery / Snowflake-style standard SQL. Date
-- functions (DATE, DATE_DIFF) may need minor tweaks on other engines.

-- ---------------------------------------------------------------------------
-- 0. Install day per player (reused by retention)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW player_install AS
SELECT
    player_id,
    DATE(MIN(event_timestamp)) AS install_date
FROM events
WHERE event_type = 'install'
GROUP BY player_id;

-- ---------------------------------------------------------------------------
-- 1. Retention: % of eligible players who return on day N after install
--    (eligible = installed at least N days before the end of the window)
-- ---------------------------------------------------------------------------
WITH window_end AS (
    SELECT DATE(MAX(event_timestamp)) AS last_day FROM events
),
active_days AS (
    SELECT DISTINCT
        e.player_id,
        DATE_DIFF(DATE(e.event_timestamp), pi.install_date, DAY) AS day_n
    FROM events e
    JOIN player_install pi USING (player_id)
    WHERE e.event_type = 'session_start'
),
eligible AS (
    SELECT
        pi.player_id,
        DATE_DIFF(w.last_day, pi.install_date, DAY) AS days_observed
    FROM player_install pi
    CROSS JOIN window_end w
)
SELECT
    n AS day_n,
    COUNT(DISTINCT CASE WHEN a.player_id IS NOT NULL THEN el.player_id END) AS returned,
    COUNT(DISTINCT el.player_id) AS eligible_players,
    ROUND(100.0 * COUNT(DISTINCT CASE WHEN a.player_id IS NOT NULL THEN el.player_id END)
          / NULLIF(COUNT(DISTINCT el.player_id), 0), 2) AS retention_pct
FROM UNNEST([1, 3, 7, 14, 30]) AS n
JOIN eligible el ON el.days_observed >= n
LEFT JOIN active_days a ON a.player_id = el.player_id AND a.day_n = n
GROUP BY n
ORDER BY n;

-- ---------------------------------------------------------------------------
-- 2. DAU: unique players with a session each day
-- ---------------------------------------------------------------------------
SELECT
    DATE(event_timestamp) AS activity_date,
    COUNT(DISTINCT player_id) AS dau
FROM events
WHERE event_type = 'session_start'
GROUP BY activity_date
ORDER BY activity_date;

-- ---------------------------------------------------------------------------
-- 3. Progression funnel: install -> level depth -> purchase
-- ---------------------------------------------------------------------------
WITH depth AS (
    SELECT
        player_id,
        MAX(CASE WHEN event_type = 'level_complete' THEN level END) AS max_level,
        MAX(CASE WHEN event_type = 'purchase' THEN 1 ELSE 0 END) AS did_purchase
    FROM events
    GROUP BY player_id
)
SELECT 'Installed'         AS stage, COUNT(*) AS players FROM depth
UNION ALL
SELECT 'Completed level 1', COUNT(*) FROM depth WHERE max_level >= 1
UNION ALL
SELECT 'Reached level 5',   COUNT(*) FROM depth WHERE max_level >= 5
UNION ALL
SELECT 'Reached level 10',  COUNT(*) FROM depth WHERE max_level >= 10
UNION ALL
SELECT 'Made a purchase',   COUNT(*) FROM depth WHERE did_purchase = 1;

-- ---------------------------------------------------------------------------
-- 4. Monetization: % paying, ARPU, ARPPU
-- ---------------------------------------------------------------------------
WITH rev AS (
    SELECT
        COUNT(DISTINCT player_id) AS total_players
    FROM events
),
pay AS (
    SELECT
        COUNT(DISTINCT player_id) AS paying_players,
        SUM(revenue)             AS total_revenue,
        COUNT(*)                 AS transactions
    FROM events
    WHERE event_type = 'purchase'
)
SELECT
    rev.total_players,
    pay.paying_players,
    ROUND(100.0 * pay.paying_players / rev.total_players, 2) AS pct_paying,
    ROUND(pay.total_revenue, 2)                              AS total_revenue,
    ROUND(pay.total_revenue / rev.total_players, 4)          AS arpu,
    ROUND(pay.total_revenue / pay.paying_players, 2)         AS arppu
FROM rev CROSS JOIN pay;
