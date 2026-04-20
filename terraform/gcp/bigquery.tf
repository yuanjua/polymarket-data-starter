resource "google_bigquery_dataset" "polymarket" {
  dataset_id  = var.bq_dataset_id
  location    = var.gcs_location
  description = "Polymarket prediction-market analytics pipeline"

  delete_contents_on_destroy = false

  depends_on = [google_project_service.apis]
}

# Bronze: raw ticks ingested from Kafka / batch loader
resource "google_bigquery_table" "raw_ticks" {
  dataset_id          = google_bigquery_dataset.polymarket.dataset_id
  table_id            = "raw_ticks"
  deletion_protection = false

  time_partitioning {
    type  = "DAY"
    field = "ts"
  }

  clustering = ["market", "asset_id"]

  schema = jsonencode([
    { name = "ts",        type = "TIMESTAMP", mode = "REQUIRED" },
    { name = "event",     type = "STRING",    mode = "REQUIRED" },
    { name = "market",    type = "STRING",    mode = "REQUIRED" },
    { name = "asset_id",  type = "STRING",    mode = "REQUIRED" },
    { name = "price",     type = "FLOAT64",   mode = "NULLABLE" },
    { name = "size",      type = "FLOAT64",   mode = "NULLABLE" },
    { name = "side",      type = "STRING",    mode = "NULLABLE" },
    { name = "best_bid",  type = "FLOAT64",   mode = "NULLABLE" },
    { name = "best_ask",  type = "FLOAT64",   mode = "NULLABLE" },
    { name = "bid_depth", type = "INT64",     mode = "NULLABLE" },
    { name = "ask_depth", type = "INT64",     mode = "NULLABLE" },
  ])
}

# Silver: staged ticks with computed spread
resource "google_bigquery_table" "stg_ticks" {
  dataset_id          = google_bigquery_dataset.polymarket.dataset_id
  table_id            = "stg_ticks"
  deletion_protection = false

  time_partitioning {
    type  = "DAY"
    field = "ts"
  }

  clustering = ["market", "asset_id"]

  schema = jsonencode([
    { name = "ts",        type = "TIMESTAMP", mode = "REQUIRED" },
    { name = "event",     type = "STRING",    mode = "REQUIRED" },
    { name = "market",    type = "STRING",    mode = "REQUIRED" },
    { name = "asset_id",  type = "STRING",    mode = "REQUIRED" },
    { name = "price",     type = "FLOAT64",   mode = "NULLABLE" },
    { name = "size",      type = "FLOAT64",   mode = "NULLABLE" },
    { name = "side",      type = "STRING",    mode = "NULLABLE" },
    { name = "best_bid",  type = "FLOAT64",   mode = "NULLABLE" },
    { name = "best_ask",  type = "FLOAT64",   mode = "NULLABLE" },
    { name = "bid_depth", type = "INT64",     mode = "NULLABLE" },
    { name = "ask_depth", type = "INT64",     mode = "NULLABLE" },
    { name = "spread",    type = "FLOAT64",   mode = "NULLABLE" },
  ])
}

# Gold: hourly spread aggregation
resource "google_bigquery_table" "market_spread_hourly" {
  dataset_id          = google_bigquery_dataset.polymarket.dataset_id
  table_id            = "market_spread_hourly"
  deletion_protection = false

  time_partitioning {
    type  = "DAY"
    field = "hour"
  }

  clustering = ["market"]

  schema = jsonencode([
    { name = "hour",       type = "TIMESTAMP", mode = "REQUIRED" },
    { name = "market",     type = "STRING",    mode = "REQUIRED" },
    { name = "asset_id",   type = "STRING",    mode = "REQUIRED" },
    { name = "avg_spread", type = "FLOAT64",   mode = "NULLABLE" },
    { name = "avg_bid",    type = "FLOAT64",   mode = "NULLABLE" },
    { name = "avg_ask",    type = "FLOAT64",   mode = "NULLABLE" },
    { name = "tick_count", type = "INT64",     mode = "NULLABLE" },
  ])
}

# Gold: hourly volume aggregation
resource "google_bigquery_table" "market_volume_hourly" {
  dataset_id          = google_bigquery_dataset.polymarket.dataset_id
  table_id            = "market_volume_hourly"
  deletion_protection = false

  time_partitioning {
    type  = "DAY"
    field = "hour"
  }

  clustering = ["market"]

  schema = jsonencode([
    { name = "hour",           type = "TIMESTAMP", mode = "REQUIRED" },
    { name = "market",         type = "STRING",    mode = "REQUIRED" },
    { name = "asset_id",       type = "STRING",    mode = "REQUIRED" },
    { name = "trade_count",    type = "INT64",     mode = "NULLABLE" },
    { name = "total_contracts", type = "FLOAT64",  mode = "NULLABLE" },
    { name = "dollar_volume",  type = "FLOAT64",   mode = "NULLABLE" },
    { name = "avg_trade_size", type = "FLOAT64",   mode = "NULLABLE" },
    { name = "max_trade_size", type = "FLOAT64",   mode = "NULLABLE" },
    { name = "vwap",           type = "FLOAT64",   mode = "NULLABLE" },
  ])
}

# Gold: hourly OHLC candles
resource "google_bigquery_table" "market_ohlc_hourly" {
  dataset_id          = google_bigquery_dataset.polymarket.dataset_id
  table_id            = "market_ohlc_hourly"
  deletion_protection = false

  time_partitioning {
    type  = "DAY"
    field = "hour"
  }

  clustering = ["market"]

  schema = jsonencode([
    { name = "hour",          type = "TIMESTAMP", mode = "REQUIRED" },
    { name = "market",        type = "STRING",    mode = "REQUIRED" },
    { name = "asset_id",      type = "STRING",    mode = "REQUIRED" },
    { name = "open",          type = "FLOAT64",   mode = "NULLABLE" },
    { name = "high",          type = "FLOAT64",   mode = "NULLABLE" },
    { name = "low",           type = "FLOAT64",   mode = "NULLABLE" },
    { name = "close",         type = "FLOAT64",   mode = "NULLABLE" },
    { name = "trades",        type = "INT64",     mode = "NULLABLE" },
    { name = "dollar_volume", type = "FLOAT64",   mode = "NULLABLE" },
  ])
}

# Batch metadata from Gamma API
resource "google_bigquery_table" "market_metadata" {
  dataset_id          = google_bigquery_dataset.polymarket.dataset_id
  table_id            = "market_metadata"
  deletion_protection = false

  time_partitioning {
    type  = "DAY"
    field = "fetched_at"
  }

  schema = jsonencode([
    { name = "fetched_at",    type = "TIMESTAMP", mode = "REQUIRED" },
    { name = "condition_id",  type = "STRING",    mode = "REQUIRED" },
    { name = "question",      type = "STRING",    mode = "NULLABLE" },
    { name = "slug",          type = "STRING",    mode = "NULLABLE" },
    { name = "category",      type = "STRING",    mode = "NULLABLE" },
    { name = "event_title",   type = "STRING",    mode = "NULLABLE" },
    { name = "yes_price",     type = "FLOAT64",   mode = "NULLABLE" },
    { name = "volume_24h",    type = "FLOAT64",   mode = "NULLABLE" },
    { name = "liquidity",     type = "FLOAT64",   mode = "NULLABLE" },
    { name = "spread",        type = "FLOAT64",   mode = "NULLABLE" },
    { name = "change_1d",     type = "FLOAT64",   mode = "NULLABLE" },
  ])
}
