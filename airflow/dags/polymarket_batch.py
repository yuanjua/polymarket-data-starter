"""
Airflow DAG -- Polymarket hourly batch archive.

Supports two backends (controlled by DEPLOY_MODE env var):
  local (default): Gamma API -> MinIO JSON, ClickHouse ticks -> MinIO Parquet
  cloud:           Gamma API -> GCS Parquet + BigQuery
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta
from io import BytesIO

from airflow import DAG
from airflow.operators.python import PythonOperator

GAMMA_API = "https://gamma-api.polymarket.com"
DEPLOY_MODE = os.environ.get("DEPLOY_MODE", "local")

# Local-mode settings
MINIO_ENDPOINT = os.environ.get("MINIO_ENDPOINT", "minio:9000")
MINIO_USER = os.environ.get("MINIO_ROOT_USER", "minioadmin")
MINIO_PASS = os.environ.get("MINIO_ROOT_PASSWORD", "minioadmin")
MINIO_BUCKET = "polymarket-archive"
CH_HOST = os.environ.get("CLICKHOUSE_HOST", "clickhouse")

# Cloud-mode settings
GCS_RAW_BUCKET = os.environ.get("GCS_RAW_BUCKET", "")
GCS_ARCHIVE_BUCKET = os.environ.get("GCS_ARCHIVE_BUCKET", "")
GCP_PROJECT = os.environ.get("GCP_PROJECT", "")
BQ_DATASET = os.environ.get("BQ_DATASET", "polymarket")


def _get_minio():
    from minio import Minio
    return Minio(MINIO_ENDPOINT, access_key=MINIO_USER, secret_key=MINIO_PASS, secure=False)


def _fetch_gamma_events(limit: int = 500) -> list[dict]:
    import requests
    events = []
    seen: set[str] = set()
    offset = 0
    while len(events) < limit:
        resp = requests.get(
            f"{GAMMA_API}/events",
            params={
                "active": "true", "closed": "false",
                "limit": 500, "offset": offset,
                "order": "volume24hr", "ascending": "false",
            },
            timeout=30,
        )
        resp.raise_for_status()
        batch = resp.json()
        if not batch:
            break
        new = 0
        for ev in batch:
            slug = ev.get("slug", "")
            if slug and slug not in seen:
                seen.add(slug)
                events.append(ev)
                new += 1
        if new == 0:
            break
        offset += len(batch)
    return events


def fetch_market_metadata(**ctx):
    """Pull latest event metadata from Gamma API and persist to storage."""
    events = _fetch_gamma_events()
    ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")

    if DEPLOY_MODE == "cloud" and GCS_RAW_BUCKET:
        import pandas as pd
        from google.cloud import storage, bigquery
        import tempfile

        rows = []
        now = datetime.utcnow()
        for ev in events:
            for m in ev.get("markets", []):
                prices = json.loads(m.get("outcomePrices") or "[]")
                rows.append({
                    "fetched_at": now,
                    "condition_id": m.get("conditionId", ""),
                    "question": m.get("question", ""),
                    "slug": m.get("slug", ""),
                    "category": "",
                    "event_title": ev.get("title", ""),
                    "yes_price": float(prices[0]) if prices else None,
                    "volume_24h": float(m.get("volume24hr") or 0),
                    "liquidity": float(m.get("liquidity") or 0),
                    "spread": float(m.get("spread") or 0),
                    "change_1d": float(m.get("oneDayPriceChange") or 0),
                })
        df = pd.DataFrame(rows)

        with tempfile.NamedTemporaryFile(suffix=".parquet") as tmp:
            df.to_parquet(tmp.name, index=False)
            client = storage.Client(project=GCP_PROJECT)
            blob = client.bucket(GCS_RAW_BUCKET).blob(f"metadata/{ts}.parquet")
            blob.upload_from_filename(tmp.name)
        print(f"Uploaded {len(df)} rows -> gs://{GCS_RAW_BUCKET}/metadata/{ts}.parquet")

        if GCP_PROJECT:
            bq = bigquery.Client(project=GCP_PROJECT)
            table_ref = f"{GCP_PROJECT}.{BQ_DATASET}.market_metadata"
            job = bq.load_table_from_dataframe(df, table_ref)
            job.result()
            print(f"Loaded {len(df)} rows -> {table_ref}")
    else:
        client = _get_minio()
        if not client.bucket_exists(MINIO_BUCKET):
            client.make_bucket(MINIO_BUCKET)

        payload = json.dumps(events, indent=2).encode()
        path = f"metadata/events_{ts}.json"
        client.put_object(MINIO_BUCKET, path, BytesIO(payload), len(payload),
                          content_type="application/json")
        print(f"Uploaded {len(events)} events -> s3://{MINIO_BUCKET}/{path}")


def archive_ticks(**ctx):
    """Archive recent ticks to the data lake."""
    ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")

    if DEPLOY_MODE == "cloud" and GCS_ARCHIVE_BUCKET:
        print("Cloud mode: no ClickHouse ticks to archive (ticks go directly to BigQuery)")
        return

    import clickhouse_connect
    import pandas as pd

    ch = clickhouse_connect.get_client(host=CH_HOST, port=8123)
    df = ch.query_df("""
        SELECT * FROM polymarket.raw_ticks
        WHERE ts >= now() - INTERVAL 1 HOUR
        ORDER BY ts
    """)

    if df.empty:
        print("No ticks to archive for the last hour")
        return

    buf = BytesIO()
    df.to_parquet(buf, index=False)
    buf.seek(0)

    client = _get_minio()
    if not client.bucket_exists(MINIO_BUCKET):
        client.make_bucket(MINIO_BUCKET)

    path = f"ticks/hourly/ticks_{ts}.parquet"
    client.put_object(MINIO_BUCKET, path, buf, buf.getbuffer().nbytes,
                      content_type="application/octet-stream")
    print(f"Archived {len(df)} rows -> s3://{MINIO_BUCKET}/{path}")


default_args = {
    "owner": "polymarket",
    "retries": 2,
    "retry_delay": timedelta(minutes=5),
}

with DAG(
    dag_id="polymarket_batch_archive",
    description="Hourly batch: Gamma API metadata + tick archival to data lake",
    default_args=default_args,
    schedule_interval="@hourly",
    start_date=datetime(2026, 1, 1),
    catchup=False,
    tags=["polymarket", "batch"],
) as dag:
    t1 = PythonOperator(task_id="fetch_market_metadata", python_callable=fetch_market_metadata)
    t2 = PythonOperator(task_id="archive_ticks", python_callable=archive_ticks)

    t1 >> t2
