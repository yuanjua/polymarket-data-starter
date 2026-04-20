CREATE DATABASE IF NOT EXISTS polymarket;

-- Bronze layer: Kafka engine table (auto-ingests from Kafka topic)
CREATE TABLE IF NOT EXISTS polymarket.raw_ticks_kafka (
    ts          String,
    event       String,
    asset_id    String,
    market      String,
    price       Nullable(Float64),
    size        Nullable(Float64),
    side        Nullable(String),
    best_bid    Nullable(Float64),
    best_ask    Nullable(Float64),
    bid_depth   Nullable(Int32),
    ask_depth   Nullable(Int32)
) ENGINE = Kafka()
SETTINGS
    kafka_broker_list = 'kafka:29092',
    kafka_topic_list = 'clob_ticks',
    kafka_group_name = 'clickhouse_consumer',
    kafka_format = 'JSONEachRow',
    kafka_num_consumers = 1,
    kafka_max_block_size = 1048576;

-- Bronze storage: MergeTree with time-series partitioning
CREATE TABLE IF NOT EXISTS polymarket.raw_ticks (
    ts          DateTime64(3) DEFAULT now64(3),
    event       LowCardinality(String),
    asset_id    String,
    market      String,
    price       Nullable(Float64),
    size        Nullable(Float64),
    side        Nullable(String),
    best_bid    Nullable(Float64),
    best_ask    Nullable(Float64),
    bid_depth   Nullable(Int32),
    ask_depth   Nullable(Int32),
    ingested_at DateTime64(3) DEFAULT now64(3)
) ENGINE = MergeTree()
PARTITION BY toYYYYMMDD(ts)
ORDER BY (market, asset_id, ts);

-- Materialized view: pipes Kafka → MergeTree continuously
CREATE MATERIALIZED VIEW IF NOT EXISTS polymarket.raw_ticks_mv
TO polymarket.raw_ticks AS
SELECT
    if(ts = '', now64(3), parseDateTimeBestEffortOrZero(ts)) AS ts,
    event,
    asset_id,
    market,
    price,
    size,
    side,
    best_bid,
    best_ask,
    bid_depth,
    ask_depth,
    now64(3) AS ingested_at
FROM polymarket.raw_ticks_kafka;

-- Spark streaming alerts (written by PySpark consumer)
CREATE TABLE IF NOT EXISTS polymarket.spark_alerts (
    ts          DateTime64(3) DEFAULT now64(3),
    alert_type  LowCardinality(String),
    market      String,
    metric      Float64,
    threshold   Float64,
    detail      String
) ENGINE = MergeTree()
PARTITION BY toYYYYMMDD(ts)
ORDER BY (alert_type, market, ts)
TTL toDateTime(ts) + INTERVAL 7 DAY;
