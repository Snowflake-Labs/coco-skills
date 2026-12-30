# Query Playbook — Good Morning CFO

This file keeps durable query structure out of `SKILL.md`. It is optional but
recommended for this query-heavy skill. Cortex Code resolves the placeholders
from `hydration_hints.yaml` during plugin hydration/rehydration; customers should not
edit this file directly.

---

## Placeholders

Every `{{token}}` below is a key in the `placeholders:` map of `hydration_hints.yaml` (format: `engine/references/output_contract.md`). Substitute literally; never guess.

| Token | Source |
|---|---|
| `{{forecast_daily_fqn}}` | daily revenue forecast (`finance.revenue.forecast_daily`) |
| `{{account_forecast_fqn}}` | weekly account forecast (`finance.revenue.account_forecast`) |
| `{{daily_usage_fqn}}` | daily consumption (`finance.consumption.daily_usage`, optional) |
| `{{cols.date}}`, `{{cols.segment_id}}`, `{{cols.actual_amount}}`, `{{cols.forecast_amount}}`, `{{cols.currency}}` | daily forecast columns |
| `{{cols.week_ending_date}}`, `{{cols.account_id}}`, `{{cols.account_name}}`, `{{cols.account_forecast_amount}}`, `{{cols.account_currency}}` | account forecast columns |
| `{{cols.usage_date}}`, `{{cols.usage_account_id}}`, `{{cols.usage_quantity}}` | daily usage columns |

---

## Query Type 1 — Revenue Performance (Daily)

**Purpose**: Yesterday's actual vs forecast, MTD pacing, QTD pacing.

> A daily forecast table holds forecast rows for days that have no actuals yet, including
> future days. Every query below finds the last day with actuals per currency
> (`last_actual_date`) and stops both actual and forecast there. Show that date in the brief.

### 1a. Headline beat/miss

```sql
WITH daily AS (
  SELECT
    {{cols.date}}                 AS activity_date,
    {{cols.currency}}             AS currency,
    SUM({{cols.actual_amount}})   AS actual_amount,
    SUM({{cols.forecast_amount}}) AS forecast_amount
  FROM {{forecast_daily_fqn}}
  WHERE {{cols.date}} < CURRENT_DATE()
  GROUP BY 1, 2
),
landed AS (
  SELECT
    *,
    MAX(IFF(actual_amount IS NOT NULL, activity_date, NULL))
      OVER (PARTITION BY currency) AS last_actual_date   -- "yesterday" = most recent landed day
  FROM daily
)
SELECT
  last_actual_date,
  currency,
  actual_amount,
  forecast_amount,
  actual_amount - forecast_amount                                 AS variance_amount,
  DIV0(actual_amount - forecast_amount, NULLIF(forecast_amount, 0)) AS variance_pct
FROM landed
WHERE activity_date = last_actual_date;
```

### 1b. MTD and QTD pacing

> `:period_start` is the first day of the month (MTD) or of the fiscal quarter (QTD, from the
> configured `fiscal_calendar`) that contains **yesterday**, so the brief on the 1st still
> covers the month that just ended. Run once per period. No row for a currency means no
> actuals have landed in that period yet: say so, do not report 0%.

```sql
WITH daily AS (
  SELECT
    {{cols.date}}                 AS activity_date,
    {{cols.currency}}             AS currency,
    SUM({{cols.actual_amount}})   AS actual_amount,
    SUM({{cols.forecast_amount}}) AS forecast_amount
  FROM {{forecast_daily_fqn}}
  WHERE {{cols.date}} >= :period_start
    AND {{cols.date}} <  CURRENT_DATE()
  GROUP BY 1, 2
),
landed AS (
  SELECT
    *,
    MAX(IFF(actual_amount IS NOT NULL, activity_date, NULL))
      OVER (PARTITION BY currency) AS last_actual_date
  FROM daily
)
SELECT
  currency,
  MAX(last_actual_date)                              AS through_date,
  SUM(actual_amount)                                 AS period_actual,
  SUM(forecast_amount)                               AS period_forecast,
  DIV0(SUM(actual_amount),
       NULLIF(SUM(forecast_amount), 0))              AS period_attainment
FROM landed
WHERE activity_date <= last_actual_date              -- same days on both sides
GROUP BY currency;
```

### 1c. Segment-level breakdown (Day-over-Day computed in SQL)

> No pre-computed DoD column is required —
> we LAG the actual_amount over (segment, ordered by date).

```sql
WITH daily AS (
  SELECT
    {{cols.date}}                AS activity_date,
    {{cols.segment_id}}          AS segment,
    {{cols.currency}}            AS currency,
    SUM({{cols.actual_amount}})  AS actual_amount,
    SUM({{cols.forecast_amount}}) AS forecast_amount
  FROM {{forecast_daily_fqn}}
  WHERE {{cols.date}} >= DATEADD(day, -7, CURRENT_DATE())
    AND {{cols.date}} <  CURRENT_DATE()              -- exclude today and future forecast days
  GROUP BY 1, 2, 3
),
with_dod AS (
  SELECT
    activity_date,
    segment,
    currency,
    actual_amount,
    forecast_amount,
    LAG(actual_amount) OVER (
      PARTITION BY segment, currency
      ORDER BY activity_date
    )                                                              AS prior_day_actual,
    actual_amount - LAG(actual_amount) OVER (
      PARTITION BY segment, currency
      ORDER BY activity_date
    )                                                              AS dod_change_amount,
    DIV0(
      actual_amount - LAG(actual_amount) OVER (
        PARTITION BY segment, currency ORDER BY activity_date
      ),
      NULLIF(LAG(actual_amount) OVER (
        PARTITION BY segment, currency ORDER BY activity_date
      ), 0)
    )                                                              AS dod_change_pct,
    MAX(IFF(actual_amount IS NOT NULL, activity_date, NULL))
      OVER (PARTITION BY currency)                                 AS last_actual_date
  FROM daily
)
SELECT *
FROM with_dod
WHERE activity_date = last_actual_date
ORDER BY actual_amount DESC;
```

---

## Query Type 2 — Top Movers (Week-over-Week computed in SQL)

**Purpose**: Top 5 accounts driving positive forecast variance, top 5 driving negative.

> Again, no pre-computed WoW column required — the two most recent weeks are compared per
> account. The current week may end up to 6 days from now; later weeks are ignored.
>
> An account with no row in the latest week counts as 0, as in 3b, so a lost account shows up
> as a negative mover. `missing_latest_week` marks it: report it as a possible contract end,
> migration or data gap to verify.

```sql
WITH weekly AS (
  SELECT
    {{cols.week_ending_date}}    AS week_end,
    {{cols.account_id}}          AS account_id,
    {{cols.account_name}}        AS account_name,
    {{cols.account_currency}}    AS currency,
    SUM({{cols.account_forecast_amount}}) AS forecast_amount
  FROM {{account_forecast_fqn}}
  WHERE {{cols.week_ending_date}} >= DATEADD(week, -3, CURRENT_DATE())
    AND {{cols.week_ending_date}} <  DATEADD(week, 1, CURRENT_DATE())
  GROUP BY 1, 2, 3, 4
),
ranked AS (
  SELECT *, DENSE_RANK() OVER (ORDER BY week_end DESC) AS week_rank  -- 1 = latest week
  FROM weekly
),
per_account AS (
  SELECT
    account_id,
    currency,
    MAX_BY(account_name, week_end)                                 AS account_name,
    SUM(IFF(week_rank = 1, forecast_amount, NULL))                 AS latest_week_forecast,
    SUM(IFF(week_rank = 2, forecast_amount, NULL))                 AS prior_week_forecast
  FROM ranked
  WHERE week_rank <= 2
  GROUP BY account_id, currency
),
latest AS (
  SELECT
    account_id,
    account_name,
    currency,
    COALESCE(latest_week_forecast, 0) - prior_week_forecast        AS wow_change_amount,
    DIV0(COALESCE(latest_week_forecast, 0) - prior_week_forecast,
         NULLIF(prior_week_forecast, 0))                           AS wow_change_pct,
    latest_week_forecast IS NULL                                   AS missing_latest_week
  FROM per_account
  WHERE prior_week_forecast IS NOT NULL  -- exclude new accounts
)
-- Each UNION ALL branch is parenthesized so its ORDER BY / LIMIT applies to
-- that branch only. Amounts are in the row's currency: rank WITHIN currency
-- (as below), or convert to the configured `reporting_currency` first and
-- rank on the converted amount. Never rank raw amounts across currencies.
(
  -- Top 5 positive movers per currency
  SELECT 'POSITIVE' AS direction, account_id, account_name, currency,
         wow_change_amount, wow_change_pct, missing_latest_week
  FROM latest
  WHERE wow_change_amount > 0
  QUALIFY ROW_NUMBER() OVER (PARTITION BY currency ORDER BY wow_change_amount DESC) <= 5
  ORDER BY currency, wow_change_amount DESC
)
UNION ALL
(
  -- Top 5 negative movers per currency
  SELECT 'NEGATIVE' AS direction, account_id, account_name, currency,
         wow_change_amount, wow_change_pct, missing_latest_week
  FROM latest
  WHERE wow_change_amount < 0
  QUALIFY ROW_NUMBER() OVER (PARTITION BY currency ORDER BY wow_change_amount ASC) <= 5
  ORDER BY currency, wow_change_amount ASC
);
```

---

## Query Type 3 — Consumption Pulse (WoW)

**Purpose**: Total usage trend WoW, top growing/declining accounts.

> If `{{daily_usage_fqn}}` resolves at LOW confidence (customer doesn't have
> a usage table), Cortex Code skips this query entirely.

> Units: `usage_quantity` is in the configured `usage_unit` setting (e.g.
> credits, compute-hours, API calls, GB). Label output with that unit.
>
> Windows: current week = the 7 full days ending yesterday
> (`[CURRENT_DATE()-7, CURRENT_DATE())`); prior week = the 7 days before that
> (`[CURRENT_DATE()-14, CURRENT_DATE()-7)`). Today's partial day is excluded
> from both so the comparison is exactly 7 days vs 7 days.

### 3a. Total usage WoW

```sql
WITH bucketed AS (
  SELECT
    CASE
      WHEN {{cols.usage_date}} >= DATEADD(day, -7, CURRENT_DATE())
       AND {{cols.usage_date}} <  CURRENT_DATE()                   THEN 'current_week'
      WHEN {{cols.usage_date}} >= DATEADD(day, -14, CURRENT_DATE())
       AND {{cols.usage_date}} <  DATEADD(day, -7, CURRENT_DATE()) THEN 'prior_week'
    END                                AS bucket,
    SUM({{cols.usage_quantity}})       AS usage_quantity
  FROM {{daily_usage_fqn}}
  WHERE {{cols.usage_date}} >= DATEADD(day, -14, CURRENT_DATE())
    AND {{cols.usage_date}} <  CURRENT_DATE()
  GROUP BY 1
)
SELECT
  MAX(CASE WHEN bucket = 'current_week' THEN usage_quantity END) AS current_week_usage_quantity,
  MAX(CASE WHEN bucket = 'prior_week'   THEN usage_quantity END) AS prior_week_usage_quantity,
  DIV0(
    MAX(CASE WHEN bucket = 'current_week' THEN usage_quantity END)
    - MAX(CASE WHEN bucket = 'prior_week' THEN usage_quantity END),
    NULLIF(MAX(CASE WHEN bucket = 'prior_week' THEN usage_quantity END), 0)
  )                                                              AS wow_growth_pct
FROM bucketed;
```

### 3b. Top growing / declining accounts

```sql
WITH per_account AS (
  SELECT
    {{cols.usage_account_id}}        AS account_id,
    SUM(CASE WHEN {{cols.usage_date}} >= DATEADD(day, -7, CURRENT_DATE())
             AND  {{cols.usage_date}} <  CURRENT_DATE()
             THEN {{cols.usage_quantity}} END) AS current_week_usage_quantity,
    SUM(CASE WHEN {{cols.usage_date}} >= DATEADD(day, -14, CURRENT_DATE())
             AND  {{cols.usage_date}} <  DATEADD(day, -7,  CURRENT_DATE())
             THEN {{cols.usage_quantity}} END) AS prior_week_usage_quantity
  FROM {{daily_usage_fqn}}
  WHERE {{cols.usage_date}} >= DATEADD(day, -14, CURRENT_DATE())
    AND {{cols.usage_date}} <  CURRENT_DATE()
  GROUP BY 1
),
deltas AS (
  SELECT
    account_id,
    COALESCE(current_week_usage_quantity, 0)                     AS current_week_usage_quantity,
    prior_week_usage_quantity,
    COALESCE(current_week_usage_quantity, 0) - prior_week_usage_quantity AS usage_change,
    DIV0(COALESCE(current_week_usage_quantity, 0) - prior_week_usage_quantity,
         NULLIF(prior_week_usage_quantity, 0))                   AS usage_change_pct
  FROM per_account
  WHERE prior_week_usage_quantity IS NOT NULL AND prior_week_usage_quantity > 0
)
(
  SELECT 'GROWING' AS direction, account_id, current_week_usage_quantity,
         prior_week_usage_quantity, usage_change, usage_change_pct
  FROM deltas
  WHERE usage_change > 0
  ORDER BY usage_change DESC
  LIMIT 5
)
UNION ALL
(
  SELECT 'DECLINING' AS direction, account_id, current_week_usage_quantity,
         prior_week_usage_quantity, usage_change, usage_change_pct
  FROM deltas
  WHERE usage_change < 0
  ORDER BY usage_change ASC
  LIMIT 5
);
```

---

## Query Type 4 — External Market Signals

Uses the `web_search` MCP tool, not SQL.
See SKILL.md → Behavior → Workflow step 2.

---

## Pitfalls

1. **Fiscal calendar assumption** — never hardcode Q1 = Jan-Mar. Always read
   the configured `fiscal_calendar` setting.
2. **Days without actuals** — "yesterday" is the last day before today that **has actuals**,
   NOT `DATEADD(day, -1, CURRENT_DATE())` and NOT the last day that has a row: forecast rows
   exist before actuals land. Pacing stops forecast at the same day as actuals. If the source
   stores 0 instead of NULL for days that have not landed, wrap the actual column in
   `NULLIF(…, 0)` before aggregating.
3. **Currency mixing** — every amount is grouped or partitioned by `currency`. Never sum or rank
   across currencies; order within currency or convert to `reporting_currency` first.
4. **NULL forecast / divide-by-zero** — every `/` is wrapped in `DIV0( …, NULLIF(…, 0) )`.
5. **New and lost accounts** — `WHERE prior_week_forecast IS NOT NULL` excludes new accounts from
   movers. Accounts missing from the latest week stay in, at 0. If many are missing at once, the
   latest week is probably only partly loaded: say so instead of listing them as losses.
6. **Segment explosion** — if `{{cols.segment_id}}` has >20 distinct values, the skill should
   roll up to top-N + "Other" before rendering. Logic lives in SKILL.md → Behavior, not here.

---

## Cortex Analyst fallback path

If `finance.revenue.forecast_daily` resolves to a **semantic view** (preferred),
the skill SHOULD prefer routing complex follow-ups ("why did segment X miss?")
through Cortex Analyst against that SV, rather than constructing additional
raw SQL. The queries above are still used for the briefing-generation path
(deterministic, cheap), but ad-hoc Q&A goes through Analyst.

Detection:
```sql
SHOW SEMANTIC VIEWS LIKE '%' IN <db>.<schema>;
-- if the resolved FQN appears here, prefer Analyst for follow-ups.
```
