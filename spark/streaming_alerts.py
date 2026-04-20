"""
Module 6 -- PySpark Structured Streaming consumer.

Reads live tick data from Kafka, computes 1-minute sliding window
aggregations, flags volume anomalies / spread spikes, and writes
alerts to both stdout and ClickHouse for dashboard consumption.
"""
import os

from pyspark.sql import SparkSession
from pyspark.sql.functions import (
    col, from_json, to_timestamp, window, current_timestamp,
    avg, max as spark_max, min as spark_min,
    count, sum as spark_sum, when, lit,
)
from pyspark.sql.types import (
    StructType, StructField, StringType, DoubleType, IntegerType,
)

KAFKA_SERVERS = os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "kafka:29092")
KAFKA_TOPIC = os.environ.get("KAFKA_TOPIC", "clob_ticks")
CH_HOST = os.environ.get("CLICKHOUSE_HOST", "clickhouse")
CH_PORT = os.environ.get("CLICKHOUSE_PORT", "8123")
CH_URL = f"http://{CH_HOST}:{CH_PORT}"

TICK_SCHEMA = StructType([
    StructField("ts", StringType()),
    StructField("event", StringType()),
    StructField("asset_id", StringType()),
    StructField("market", StringType()),
    StructField("price", DoubleType()),
    StructField("size", DoubleType()),
    StructField("side", StringType()),
    StructField("best_bid", DoubleType()),
    StructField("best_ask", DoubleType()),
    StructField("bid_depth", IntegerType()),
    StructField("ask_depth", IntegerType()),
])


def _ensure_ch_table():
    """Create the spark_alerts table in ClickHouse if it doesn't exist."""
    import urllib.request
    sql = """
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
    TTL toDateTime(ts) + INTERVAL 7 DAY
    """
    try:
        req = urllib.request.Request(CH_URL, data=sql.encode(), method="POST")
        urllib.request.urlopen(req, timeout=10)
        print("spark_alerts table ready")
    except Exception as e:
        print(f"Could not create spark_alerts table: {e}")


def _insert_alert(alert_type: str, market: str, metric: float, threshold: float, detail: str):
    """Insert a single alert row into ClickHouse."""
    import urllib.request, json
    row = json.dumps({
        "alert_type": alert_type, "market": market,
        "metric": round(metric, 4), "threshold": round(threshold, 4),
        "detail": detail,
    })
    sql = f"INSERT INTO polymarket.spark_alerts FORMAT JSONEachRow\n{row}"
    try:
        req = urllib.request.Request(CH_URL, data=sql.encode(), method="POST")
        urllib.request.urlopen(req, timeout=5)
    except Exception:
        pass


def process_alerts(batch_df, epoch_id):
    """Check each micro-batch for volume / spread anomalies."""
    if batch_df.count() == 0:
        return

    rows = batch_df.collect()
    for row in rows:
        market = row["market"]
        trade_count = row["trade_count"]
        total_vol = row["total_volume"] or 0
        max_size = row["max_trade_size"] or 0
        avg_spread = row["avg_spread"] or 0

        if trade_count >= 5 and max_size > 0:
            avg_size = total_vol / trade_count if trade_count else 0
            if max_size > avg_size * 3:
                detail = f"max_size={max_size:.2f} avg={avg_size:.2f} trades={trade_count}"
                print(f"ALERT VOLUME_SPIKE | market={market} {detail}")
                _insert_alert("VOLUME_SPIKE", market, max_size, avg_size * 3, detail)

        if avg_spread and avg_spread > 0.05:
            detail = f"avg_spread={avg_spread:.4f} trades={trade_count}"
            print(f"ALERT WIDE_SPREAD  | market={market} {detail}")
            _insert_alert("WIDE_SPREAD", market, avg_spread, 0.05, detail)


def main():
    _ensure_ch_table()

    spark = (
        SparkSession.builder
        .appName("PolymarketAlerts")
        .config("spark.sql.shuffle.partitions", "2")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("WARN")

    raw = (
        spark.readStream
        .format("kafka")
        .option("kafka.bootstrap.servers", KAFKA_SERVERS)
        .option("subscribe", KAFKA_TOPIC)
        .option("startingOffsets", "latest")
        .option("failOnDataLoss", "false")
        .load()
    )

    parsed = (
        raw.select(from_json(col("value").cast("string"), TICK_SCHEMA).alias("d"))
        .select("d.*")
        .withColumn("timestamp", to_timestamp(col("ts")))
        .filter(col("timestamp").isNotNull())
    )

    spread_col = when(
        (col("best_bid").isNotNull()) & (col("best_ask").isNotNull()),
        col("best_ask") - col("best_bid"),
    )

    windowed = (
        parsed
        .withWatermark("timestamp", "2 minutes")
        .groupBy(window(col("timestamp"), "1 minute", "30 seconds"), col("market"))
        .agg(
            count(when(col("event") == "trade", True)).alias("trade_count"),
            spark_sum(when(col("event") == "trade", col("size"))).alias("total_volume"),
            spark_max(when(col("event") == "trade", col("size"))).alias("max_trade_size"),
            avg(spread_col).alias("avg_spread"),
            spark_min(col("best_bid")).alias("min_bid"),
            spark_max(col("best_ask")).alias("max_ask"),
            count("*").alias("total_ticks"),
        )
    )

    query = (
        windowed.writeStream
        .outputMode("update")
        .foreachBatch(process_alerts)
        .trigger(processingTime="30 seconds")
        .start()
    )

    query.awaitTermination()


if __name__ == "__main__":
    main()
