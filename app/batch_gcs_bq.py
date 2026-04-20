"""
Cloud batch loader — fetches Polymarket data and writes to GCS + BigQuery.

Used by the Airflow DAG (or standalone) in cloud deployment mode.
Replaces the local MinIO/ClickHouse archiving flow.
"""
from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests

GAMMA_API = "https://gamma-api.polymarket.com"
GCS_RAW_BUCKET = os.environ.get("GCS_RAW_BUCKET", "")
GCS_ARCHIVE_BUCKET = os.environ.get("GCS_ARCHIVE_BUCKET", "")
BQ_DATASET = os.environ.get("BQ_DATASET", "polymarket")
BQ_PROJECT = os.environ.get("GCP_PROJECT", "")


def fetch_gamma_metadata(limit: int = 2000) -> pd.DataFrame:
    """Fetch active market metadata from Gamma API."""
    session = requests.Session()
    session.headers["Accept"] = "application/json"

    raw = []
    seen: set[str] = set()
    offset = 0
    while len(raw) < limit:
        r = session.get(f"{GAMMA_API}/markets", params={
            "active": "true", "closed": "false",
            "limit": 500, "offset": offset,
            "order": "volume24hr", "ascending": "false",
        }, timeout=30)
        batch = r.json()
        if not batch:
            break
        for m in batch:
            cid = m.get("conditionId", "")
            if cid and cid not in seen:
                seen.add(cid)
                raw.append(m)
        offset += len(batch)

    rows = []
    now = datetime.now(timezone.utc)
    for m in raw:
        prices = json.loads(m.get("outcomePrices") or "[]")
        evts = m.get("events") or []
        ev = evts[0] if evts else {}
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
    return pd.DataFrame(rows)


def upload_to_gcs(df: pd.DataFrame, bucket: str, prefix: str = "metadata") -> str:
    """Write DataFrame as Parquet to GCS. Returns the GCS URI."""
    from google.cloud import storage

    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    blob_name = f"{prefix}/{ts}.parquet"

    with tempfile.NamedTemporaryFile(suffix=".parquet") as tmp:
        df.to_parquet(tmp.name, index=False)
        client = storage.Client(project=BQ_PROJECT)
        blob = client.bucket(bucket).blob(blob_name)
        blob.upload_from_filename(tmp.name)

    uri = f"gs://{bucket}/{blob_name}"
    print(f"  Uploaded {len(df)} rows → {uri}")
    return uri


def append_to_bigquery(df: pd.DataFrame, table: str):
    """Append DataFrame rows to a BigQuery table."""
    from google.cloud import bigquery

    client = bigquery.Client(project=BQ_PROJECT)
    table_ref = f"{BQ_PROJECT}.{BQ_DATASET}.{table}"
    job = client.load_table_from_dataframe(df, table_ref)
    job.result()
    print(f"  Loaded {len(df)} rows → {table_ref}")


def run_batch():
    """Full batch: fetch metadata → GCS (data lake) → BigQuery."""
    print("=" * 60)
    print("  CLOUD BATCH LOADER")
    print("=" * 60)

    print("\n  Fetching Gamma metadata...")
    meta = fetch_gamma_metadata()
    print(f"  Fetched {len(meta)} markets")

    if GCS_RAW_BUCKET:
        print(f"\n  Writing to GCS ({GCS_RAW_BUCKET})...")
        upload_to_gcs(meta, GCS_RAW_BUCKET, prefix="metadata")
    else:
        print("\n  GCS_RAW_BUCKET not set, skipping GCS upload")

    if BQ_PROJECT:
        print(f"\n  Appending to BigQuery ({BQ_DATASET}.market_metadata)...")
        append_to_bigquery(meta, "market_metadata")
    else:
        print("\n  GCP_PROJECT not set, skipping BigQuery load")

    print("\n  Batch complete.")


if __name__ == "__main__":
    run_batch()
