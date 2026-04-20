{{
  config(
    materialized = 'table',
    engine       = 'MergeTree()',
    order_by     = '(market, asset_id, hour)'
  )
}}

SELECT
    toStartOfHour(ts)                   AS hour,
    market,
    asset_id,
    avg(spread)                         AS avg_spread,
    min(spread)                         AS min_spread,
    max(spread)                         AS max_spread,
    avg(best_bid)                       AS avg_bid,
    avg(best_ask)                       AS avg_ask,
    count(*)                            AS tick_count
FROM {{ ref('stg_ticks') }}
WHERE spread IS NOT NULL
GROUP BY market, asset_id, toStartOfHour(ts)
