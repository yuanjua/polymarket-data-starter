{{
  config(
    materialized = 'table',
    engine       = 'MergeTree()',
    order_by     = '(market, asset_id, hour)'
  )
}}

SELECT
    toStartOfHour(ts)                                           AS hour,
    market,
    asset_id,
    countIf(event = 'trade')                                    AS trade_count,
    sumIf(size, event = 'trade')                                AS total_contracts,
    sumIf(price * size, event = 'trade')                        AS dollar_volume,
    avgIf(size, event = 'trade')                                AS avg_trade_size,
    maxIf(size, event = 'trade')                                AS max_trade_size,
    avgIf(price, event = 'trade')                               AS vwap,
    count(*)                                                    AS total_ticks,
    uniqExact(asset_id)                                         AS unique_assets
FROM {{ ref('stg_ticks') }}
GROUP BY market, asset_id, toStartOfHour(ts)
