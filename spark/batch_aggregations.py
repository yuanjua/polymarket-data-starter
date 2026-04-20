"""
Module 7 -- PySpark Batch Aggregation Job.

Reads raw tick data from ClickHouse (Bronze layer), computes hourly market
aggregations (OHLCV, spread stats, volatility metrics), and writes results
back to ClickHouse gold tables.

Designed to run periodically (e.g. via Airflow or cron) as a complement to
the streaming alerts job. Showcases Spark's batch processing capabilities
on top of the same data warehouse.

Usage:
  spark-submit batch_aggregations.py                    # process last 24h
  spark-submit batch_aggregations.py --hours 168       # process last 7 days
"""
import os
import sys
import argparse
from datetime import datetime, timedelta

from pyspark.sql import SparkSession
from pyspark.sql.functions import (
    col, lit, hour, to_date,
    avg, max as spark_max, min as spark_min,
    count, sum as spark_sum, first, last,
    stddev, when, round as spark_round,
    date_trunc,
)

CH_HOST = os.environ.get("CLICKHOUSE_HOST", "clickhouse")
CH_PORT = os.environ.get("CLICKHOUSE_PORT", "8123")
CH_URL = f"jdbc:clickhouse://{CH_HOST}:{CH_PORT}/polymarket"
CH_HTTP_URL = f"http://{CH_HOST}:{CH_PORT}"


def _ensure_gold_tables():
    """Create gold tables in ClickHouse if they don't exist."""
    import urllib.request

    tables = [
        """
        CREATE TABLE IF NOT EXISTS polymarket.spark_market_hourly (
            hour            DateTime,
            market          String,
            asset_id        String,
            open_price      Nullable(Float64),
            high_price      Nullable(Float64),
            low_price       Nullable(Float64),
            close_price     Nullable(Float64),
            trade_count     UInt64,
            total_volume    Float64,
            dollar_volume   Float64,
            avg_spread      Nullable(Float64),
            max_spread      Nullable(Float64),
            volatility      Nullable(Float64),
            tick_count      UInt64,
            computed_at     DateTime DEFAULT now()
        ) ENGINE = ReplacingMergeTree(computed_at)
        PARTITION BY toYYYYMMDD(hour)
        ORDER BY (market, asset_id, hour)
        """,
        """
        CREATE TABLE IF NOT EXISTS polymarket.spark_market_daily (
            day             Date,
            market          String,
            asset_id        String,
            open_price      Nullable(Float64),
            high_price      Nullable(Float64),
            low_price       Nullable(Float64),
            close_price     Nullable(Float64),
            trade_count     UInt64,
            total_volume    Float64,
            unique_assets   UInt32,
            avg_spread      Nullable(Float64),
            volatility      Nullable(Float64),
            computed_at     DateTime DEFAULT now()
        ) ENGINE = ReplacingMergeTree(computed_at)
        PARTITION BY toYYYYMM(day)
        ORDER BY (market, asset_id, day)
        """,
    ]

    for sql in tables:
        try:
            req = urllib.request.Request(CH_HTTP_URL, data=sql.encode(), method="POST")
            urllib.request.urlopen(req, timeout=10)
        except Exception as e:
            print(f"Warning: Could not create table: {e}")

    print("Gold tables ready")


def _write_to_clickhouse(df, table_name):
    """Write a Spark DataFrame to ClickHouse via HTTP inserts."""
    import urllib.request
    import json

    rows = df.collect()
    if not rows:
        print(f"  No rows to write to {table_name}")
        return

    lines = []
    for row in rows:
        d = row.asDict()
        for k, v in d.items():
            if v is None:
                d[k] = None
            elif hasattr(v, 'isoformat'):
                d[k] = str(v)
        lines.append(json.dumps(d))

    payload = f"INSERT INTO polymarket.{table_name} FORMAT JSONEachRow\n" + "\n".join(lines)
    try:
        req = urllib.request.Request(CH_HTTP_URL, data=payload.encode(), method="POST")
        urllib.request.urlopen(req, timeout=30)
        print(f"  Wrote {len(rows)} rows to {table_name}")
    except Exception as e:
        print(f"  Error writing to {table_name}: {e}")


def run_batch(hours: int = 24):
    """Run Spark batch aggregation over raw_ticks data."""
    _ensure_gold_tables()

    spark = (
        SparkSession.builder
        .appName("PolymarketBatchAggregation")
        .config("spark.sql.shuffle.partitions", "4")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("WARN")

    cutoff = (datetime.utcnow() - timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M:%S")
    print(f"\nProcessing data since {cutoff} ({hours}h lookback)")

    query = f"""
        SELECT ts, event, asset_id, market, price, size, side,
               best_bid, best_ask, bid_depth, ask_depth
        FROM polymarket.raw_ticks
        WHERE ts >= '{cutoff}'
    """

    try:
        import urllib.request
        req = urllib.request.Request(
            f"{CH_HTTP_URL}/?default_format=JSONEachRow",
            data=query.encode(), method="POST"
        )
        resp = urllib.request.urlopen(req, timeout=60)
        data = resp.read().decode()
    except Exception as e:
        print(f"Error reading from ClickHouse: {e}")
        spark.stop()
        return

    if not data.strip():
        print("No data found in the specified time range")
        spark.stop()
        return

    import json
    rows = [json.loads(line) for line in data.strip().split("\n") if line.strip()]
    print(f"Loaded {len(rows)} raw ticks from ClickHouse")

    if not rows:
        spark.stop()
        return

    from pyspark.sql.types import (
        StructType, StructField, StringType, DoubleType, IntegerType,
    )
    schema = StructType([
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

    for row in rows:
        for k in ("price", "size", "best_bid", "best_ask"):
            v = row.get(k)
            row[k] = float(v) if v is not None and v != "" else None
        for k in ("bid_depth", "ask_depth"):
            v = row.get(k)
            row[k] = int(v) if v is not None and v != "" else None

    raw_df = spark.createDataFrame(rows, schema=schema)
    raw_df = raw_df.withColumn("ts_parsed", col("ts").cast("timestamp"))
    raw_df = raw_df.withColumn("hour_bucket", date_trunc("hour", col("ts_parsed")))
    raw_df = raw_df.withColumn("day_bucket", to_date(col("ts_parsed")))

    spread_col = when(
        col("best_bid").isNotNull() & col("best_ask").isNotNull(),
        col("best_ask") - col("best_bid")
    )

    # ─── Hourly Aggregation ───────────────────────────────────────────
    print("\n── Computing hourly aggregations...")
    trades_df = raw_df.filter(col("event") == "trade")

    hourly = (
        raw_df
        .groupBy("hour_bucket", "market", "asset_id")
        .agg(
            count(when(col("event") == "trade", True)).alias("trade_count"),
            spark_sum(when(col("event") == "trade", col("size"))).alias("total_volume"),
            spark_sum(when(col("event") == "trade", col("price") * col("size"))).alias("dollar_volume"),
            avg(spread_col).alias("avg_spread"),
            spark_max(spread_col).alias("max_spread"),
            spark_min(when(col("event") == "trade", col("price"))).alias("low_price"),
            spark_max(when(col("event") == "trade", col("price"))).alias("high_price"),
            stddev(when(col("event") == "trade", col("price"))).alias("volatility"),
            count("*").alias("tick_count"),
        )
    )

    hourly = hourly.withColumnRenamed("hour_bucket", "hour")
    hourly = hourly.fillna(0, subset=["trade_count", "total_volume", "dollar_volume", "tick_count"])
    hourly = hourly.select(
        "hour", "market", "asset_id",
        lit(None).cast("double").alias("open_price"),
        spark_round("high_price", 4).alias("high_price"),
        spark_round("low_price", 4).alias("low_price"),
        lit(None).cast("double").alias("close_price"),
        "trade_count", 
        spark_round("total_volume", 2).alias("total_volume"),
        spark_round("dollar_volume", 2).alias("dollar_volume"),
        spark_round("avg_spread", 6).alias("avg_spread"),
        spark_round("max_spread", 6).alias("max_spread"),
        spark_round("volatility", 6).alias("volatility"),
        "tick_count",
    )

    hourly_count = hourly.count()
    print(f"  {hourly_count} hourly market rows computed")
    _write_to_clickhouse(hourly, "spark_market_hourly")

    # ─── Daily Aggregation ────────────────────────────────────────────
    print("\n── Computing daily aggregations...")
    daily = (
        raw_df
        .groupBy("day_bucket", "market", "asset_id")
        .agg(
            count(when(col("event") == "trade", True)).alias("trade_count"),
            spark_sum(when(col("event") == "trade", col("size"))).alias("total_volume"),
            spark_min(when(col("event") == "trade", col("price"))).alias("low_price"),
            spark_max(when(col("event") == "trade", col("price"))).alias("high_price"),
            avg(spread_col).alias("avg_spread"),
            stddev(when(col("event") == "trade", col("price"))).alias("volatility"),
            count("*").alias("tick_count"),
        )
    )

    daily = daily.withColumnRenamed("day_bucket", "day")
    daily = daily.fillna(0, subset=["trade_count", "total_volume"])
    daily = daily.select(
        "day", "market", "asset_id",
        lit(None).cast("double").alias("open_price"),
        spark_round("high_price", 4).alias("high_price"),
        spark_round("low_price", 4).alias("low_price"),
        lit(None).cast("double").alias("close_price"),
        "trade_count",
        spark_round("total_volume", 2).alias("total_volume"),
        lit(1).cast("int").alias("unique_assets"),
        spark_round("avg_spread", 6).alias("avg_spread"),
        spark_round("volatility", 6).alias("volatility"),
    )

    daily_count = daily.count()
    print(f"  {daily_count} daily market rows computed")
    _write_to_clickhouse(daily, "spark_market_daily")

    # ─── Summary ──────────────────────────────────────────────────────
    print(f"\n{'═'*60}")
    print(f"  SPARK BATCH AGGREGATION COMPLETE")
    print(f"  Time range: {cutoff} → now")
    print(f"  Hourly rows: {hourly_count}")
    print(f"  Daily rows:  {daily_count}")
    print(f"{'═'*60}\n")

    spark.stop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Spark batch aggregation for Polymarket data")
    parser.add_argument("--hours", type=int, default=24, help="Hours of data to process (default: 24)")
    args = parser.parse_args()
    run_batch(args.hours)
