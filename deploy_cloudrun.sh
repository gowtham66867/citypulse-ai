#!/bin/bash
# Deploy CityPulse AI to Google Cloud Run
set -e

PROJECT_ID="${GCP_PROJECT:-$(gcloud config get-value project)}"
REGION="${REGION:-us-central1}"
SERVICE="citypulse-ai"
IMAGE="gcr.io/$PROJECT_ID/$SERVICE"

echo "🚀 Building and deploying CityPulse AI to Cloud Run..."
echo "   Project : $PROJECT_ID"
echo "   Region  : $REGION"

# Build & push
gcloud builds submit --tag "$IMAGE" .

# Deploy
gcloud run deploy "$SERVICE" \
  --image "$IMAGE" \
  --platform managed \
  --region "$REGION" \
  --allow-unauthenticated \
  --port 8080 \
  --memory 512Mi \
  --cpu 1 \
  --set-env-vars "ANTHROPIC_API_KEY=$ANTHROPIC_API_KEY" \
  --set-env-vars "AIRNOW_API_KEY=${AIRNOW_API_KEY:-}" \
  --min-instances 0 \
  --max-instances 3

URL=$(gcloud run services describe "$SERVICE" --region "$REGION" --format "value(status.url)")
echo ""
echo "✅ Deployed! Live at: $URL"
