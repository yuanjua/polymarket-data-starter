{{
  config(
    materialized = 'incremental',
    engine       = 'MergeTree()',
    order_by     = '(market, asset_id, ts)',
    partition_by = 'toYYYYMMDD(ts)',
    incremental_strategy = 'append'
  )
}}

SELECT
    ts,
    event,
    asset_id,
    market,
    price,
    size,
    side,
    best_bid,
    best_ask,
    CASE
        WHEN best_bid IS NOT NULL AND best_ask IS NOT NULL
        THEN best_ask - best_bid
        ELSE NULL
    END AS spread,
    bid_depth,
    ask_depth,
    ingested_at
FROM {{ source('polymarket', 'raw_ticks') }}
WHERE event != ''
  AND ts > toDateTime64('2024-01-01', 3)
{% if is_incremental() %}
  AND ingested_at > (SELECT max(ingested_at) FROM {{ this }})
{% endif %}
