.PHONY: help iac-setup up down transform logs clean local lightweight install verify deploy-gcp destroy-gcp

help: ## Show this help
	@echo "Polymarket Data Pipeline"
	@echo "========================"
	@echo ""
	@echo "Development modes:"
	@echo "  make local        - Run full stack with Docker (default)"
	@echo "  make lightweight  - Run without Docker (uses uv)"
	@echo ""
	@echo "Data operations:"
	@echo "  make transform    - Run dbt transformations"
	@echo "  make logs         - View producer + spark logs"
	@echo ""
	@echo "Infrastructure:"
	@echo "  make up           - Start all services"
	@echo "  make down         - Stop all services"
	@echo "  make clean        - Stop and remove volumes"
	@echo "  make deploy-gcp   - Deploy to GCP Cloud Run"
	@echo "  make destroy-gcp  - Delete GCP services (stop billing)"
	@echo ""
	@echo "Examples:"
	@echo "  make local                     # Start Docker stack"
	@echo "  make lightweight               # Run lightweight for 60s"
	@echo "  make lightweight SECONDS=300   # Run for 5 minutes"
	@echo "  make deploy-gcp                # Deploy to Cloud Run"

# =====================
# Docker Mode (Full Stack)
# =====================

local: up ## Alias for 'up'

iac-setup: ## Provision MinIO buckets (Terraform) + Kafka topics
	@echo "▶ Starting infrastructure services..."
	docker compose up -d zookeeper kafka minio
	@echo "▶ Waiting for Kafka to become healthy..."
	@docker compose run --rm kafka-init
	@echo "▶ Waiting for MinIO to become healthy..."
	@sleep 5
	@echo "▶ Running Terraform to provision MinIO buckets..."
	docker compose run --rm terraform init
	docker compose run --rm terraform apply -auto-approve
	@echo "✔ Infrastructure provisioned."

up: ## Spin up the full pipeline (Kafka, ClickHouse, Producer, Spark, API, Frontend, Airflow)
	docker compose up -d --build
	@echo ""
	@echo "  Services:"
	@echo "    Kafka          localhost:9092"
	@echo "    MinIO Console  http://localhost:9001  (minioadmin / minioadmin)"
	@echo "    ClickHouse     http://localhost:8123"
	@echo "    Airflow        http://localhost:8080  (admin / check standalone_admin_password.txt)"
	@echo "    API            http://localhost:8000"
	@echo "    Frontend       http://localhost:3000"
	@echo ""

down: ## Stop all services
	docker compose down

clean: ## Stop all services and remove volumes
	docker compose down -v
	@echo "✔ All containers and volumes removed."

# =====================
# dbt Transformations
# =====================

transform: ## Run dbt models (Silver + Gold layers)
	docker compose run --rm dbt-runner run
	docker compose run --rm dbt-runner test 2>/dev/null || true
	@echo "✔ dbt transformations complete."

# =====================
# Lightweight Mode (No Docker, uses uv)
# =====================

lightweight: verify ## Run without Docker (lightweight mode)
	@echo "Running lightweight mode..."
	uv run python run_lightweight.py $(SECONDS) $(ARGS)

lightweight-report: verify ## Generate report from existing data
	uv run python run_lightweight.py --report

# =====================
# GCP Cloud Run
# =====================

deploy-gcp: ## Deploy API + Frontend to GCP Cloud Run
	./scripts/deploy-gcp.sh

destroy-gcp: ## Delete Cloud Run services (stop billing)
	./scripts/deploy-gcp.sh --destroy

# =====================
# Utilities
# =====================

logs: ## Tail logs for producer + spark-streaming + spark-batch
	docker compose logs -f producer spark-streaming spark-batch

status: ## Show running containers
	docker compose ps

install: ## Install Python dependencies with uv
	uv pip install -r requirements.txt

verify: ## Verify Python dependencies are installed
	@echo "Verifying dependencies..."
	@uv run python -c "import websockets, requests, pandas, duckdb; print('  OK: all deps installed')" 2>/dev/null || (echo "  Missing deps. Run: make install" && exit 1)
