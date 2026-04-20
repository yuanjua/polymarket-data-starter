{{
  config(
    materialized = 'table',
    engine       = 'MergeTree()',
    order_by     = '(market, asset_id, hour)'
  )
}}

SELECT
    toStartOfHour(ts)                                             AS hour,
    market,
    asset_id,
    argMinIf(price, ts, event = 'trade' AND price IS NOT NULL)    AS open,
    maxIf(price, event = 'trade')                                 AS high,
    minIf(price, event = 'trade' AND price > 0)                   AS low,
    argMaxIf(price, ts, event = 'trade' AND price IS NOT NULL)    AS close,
    countIf(event = 'trade')                                      AS trades,
    sumIf(price * size, event = 'trade')                          AS dollar_volume
FROM {{ ref('stg_ticks') }}
WHERE event = 'trade' AND price IS NOT NULL
GROUP BY market, asset_id, toStartOfHour(ts)
HAVING trades >= 1
