# Polymarket Data Engineering Pipeline

Markets pass signals more quickly than news websites. This project aims to explore data engineering pipelines for getting real time stories: an end-to-end data pipeline for [Polymarket](https://polymarket.com) prediction markets, consisting of WebSocket ingestion, Kafka streaming, ClickHouse/BigQuery warehousing, dbt transforms, PySpark alerts, and a Next.js analytics dashboard with 1-second live streaming.

![](./docs/page.png)

**Live Demo:** [polymarket-frontend-110181155804.us-central1.run.app](https://polymarket-frontend-110181155804.us-central1.run.app)

## Architecture

```
Polymarket WS ─► Producer ─► Kafka ──┬──► ClickHouse (Kafka Engine → MergeTree)
                                     │        ├─► Spark Batch (hourly/daily aggregations)
                                     │        ├─► dbt (Silver / Gold layers)
                                     │        └─► Airflow → MinIO / GCS (archive)
                                     └──► Spark Structured Streaming → alerts

Polymarket WS ─► FastAPI (SSE 1s stream) ─► Next.js Dashboard
Gamma API ─────► FastAPI (REST) ──────────► Next.js Dashboard
```

## Quick Start — Three Deployment Modes

### 1. Dev (No Docker)

Fastest way to iterate. Runs everything in a single Python process with DuckDB. Uses `uv` for dependency management.

```bash
uv pip install -r requirements.txt
uv run python run_lightweight.py            # Stream for 60s, print report
# or
make lightweight                            # Same thing via Make
```

### 2. Local Docker

Full production-like stack: Kafka, ClickHouse, Spark (streaming + batch), Airflow, dbt, MinIO, API, Frontend.

```bash
make up                              # Build & start all 10 services
```

| Service     | URL                    |
|-------------|------------------------|
| Frontend    | http://localhost:3000   |
| API         | http://localhost:8000   |
| ClickHouse  | http://localhost:8123   |
| MinIO       | http://localhost:9001   |
| Airflow     | http://localhost:8080   |

```bash
make down                            # Stop all services
make clean                           # Stop + remove volumes
make logs                            # Tail producer + spark logs
make transform                       # Run dbt manually
```

### 3. GCP Cloud (Cloud Run)

Serverless deployment with auto-scaling. API and Frontend run on Cloud Run; BigQuery and GCS are provisioned by Terraform.

First auth.

```bash
gcloud auth login

gcloud config set project YOUR_PROJECT_ID

gcloud services enable \
  artifactregistry.googleapis.com \
  cloudrun.googleapis.com \
  run.googleapis.com
```

Then, deploy.

```bash
# One-command deploy (builds, pushes, deploys both services)
make deploy-gcp

# Or with explicit project:
GCP_PROJECT_ID=my-project make deploy-gcp

# Tear down (stop billing)
make destroy-gcp
```

<details>
<summary>Manual step-by-step</summary>

```bash
# 1. Provision infrastructure (first time only)
cd terraform/gcp
cp terraform.tfvars.example terraform.tfvars   # Set project_id
terraform init && terraform apply

# 2. Deploy services
./scripts/deploy-gcp.sh
```

</details>

#### CI/CD (GitHub Actions)

Two workflows automate GCP deployments:

- **`gcp-provision.yml`** — Terraform plan/apply/destroy (manual trigger)
- **`gcp-deploy.yml`** — Build, push, and deploy to Cloud Run (on push to `main` or manual)

Required GitHub settings:
- **Vars:** `GCP_PROJECT_ID`, `GCP_REGION`
- **Secrets:** `GCP_WIF_PROVIDER`, `GCP_SA_EMAIL` (Workload Identity Federation)

#### GCE VM (Full Stack on Cloud)

For running the Docker Compose stack on a cloud VM:

```bash
cd terraform/gcp
# In terraform.tfvars, set: create_vm = true
terraform apply
# SSH into VM → make up
```

## Project Structure

```
app/                     FastAPI backend + data layer + analysis toolkits
frontend/                Next.js 16 + Tailwind CSS 4 + Recharts
producer/                Kafka producer (WebSocket → clob_ticks)
spark/                   PySpark (streaming alerts + batch aggregations)
dbt_transforms/          dbt models (Bronze → Silver → Gold)
airflow/                 Airflow DAGs (batch archive to data lake)
clickhouse/              ClickHouse DDL
terraform/gcp/           BigQuery + GCS + Cloud Run + Artifact Registry + GCE VM
.github/workflows/       CI/CD for GCP provisioning and deployment
docker-compose.yml       Full local stack (10 services)
Makefile                 Common commands
```

## Data Flow

1. **Producer** connects to Polymarket CLOB WebSocket, publishes to Kafka `clob_ticks`
2. **ClickHouse** Kafka Engine auto-ingests to `raw_ticks` (Bronze), partitioned by day
3. **Spark Streaming** consumes Kafka in real-time, computes sliding-window anomaly detection → `spark_alerts`
4. **Spark Batch** reads ClickHouse hourly, computes OHLCV + volatility + spread aggregations → `spark_market_hourly`, `spark_market_daily`
5. **dbt** builds Silver (`stg_ticks`) and Gold (`market_spread_hourly`, `market_volume_hourly`, `market_ohlc_hourly`)
6. **Airflow** hourly DAG: Gamma API → MinIO/GCS + BigQuery
7. **FastAPI** serves market analytics + SSE live stream (1s cadence)
8. **Next.js** renders interactive charts across Home, Market Overview, and News Desk

## Tear Down GCP (Stop Billing)

```bash
# Via Terraform CLI
cd terraform/gcp && terraform destroy -auto-approve

# Via GitHub Actions (manual trigger with action=destroy)
# Or delete services directly:
gcloud run services delete polymarket-api --region us-central1 --quiet
gcloud run services delete polymarket-frontend --region us-central1 --quiet
```
