#!/usr/bin/env bash
set -euo pipefail

# Polymarket GCP Cloud Run Deployment
# Usage: ./scripts/deploy-gcp.sh [--destroy]

REGION="${GCP_REGION:-us-central1}"
PROJECT_ID="${GCP_PROJECT_ID:-$(gcloud config get-value project 2>/dev/null)}"
REGISTRY="${REGION}-docker.pkg.dev/${PROJECT_ID}/polymarket"

if [[ -z "$PROJECT_ID" ]]; then
  echo "ERROR: Set GCP_PROJECT_ID or run 'gcloud config set project <id>'"
  exit 1
fi

echo "Project: $PROJECT_ID | Region: $REGION"

if [[ "${1:-}" == "--destroy" ]]; then
  echo "Destroying Cloud Run services..."
  gcloud run services delete polymarket-api --region="$REGION" --quiet 2>/dev/null || true
  gcloud run services delete polymarket-frontend --region="$REGION" --quiet 2>/dev/null || true
  echo "Done. Services deleted."
  exit 0
fi

# Configure Docker
gcloud auth configure-docker "${REGION}-docker.pkg.dev" --quiet

# Build & push API
echo "Building API image..."
docker build --platform linux/amd64 \
  -t "${REGISTRY}/api:latest" -f Dockerfile.api .
docker push "${REGISTRY}/api:latest"

# Deploy API
echo "Deploying API to Cloud Run..."
gcloud run deploy polymarket-api \
  --image "${REGISTRY}/api:latest" \
  --region "$REGION" --allow-unauthenticated \
  --memory 512Mi --cpu 1 --port 8000 \
  --min-instances 0 --max-instances 1

# Get API URL
API_URL=$(gcloud run services describe polymarket-api \
  --region "$REGION" --format 'value(status.url)')
echo "API deployed: $API_URL"

# Build & push Frontend
echo "Building Frontend image..."
docker build --platform linux/amd64 \
  -t "${REGISTRY}/frontend:latest" \
  -f Dockerfile.frontend --build-arg NEXT_PUBLIC_API_URL="$API_URL" .
docker push "${REGISTRY}/frontend:latest"

# Deploy Frontend
echo "Deploying Frontend to Cloud Run..."
gcloud run deploy polymarket-frontend \
  --image "${REGISTRY}/frontend:latest" \
  --region "$REGION" --allow-unauthenticated \
  --memory 256Mi --cpu 1 --port 3000 \
  --min-instances 0 --max-instances 1 \
  --set-env-vars "API_URL=${API_URL},NEXT_PUBLIC_API_URL=${API_URL}"

FRONTEND_URL=$(gcloud run services describe polymarket-frontend \
  --region "$REGION" --format 'value(status.url)')

echo ""
echo "═══════════════════════════════════════════════"
echo "  DEPLOYMENT COMPLETE"
echo "  API:      $API_URL"
echo "  Frontend: $FRONTEND_URL"
echo "═══════════════════════════════════════════════"
