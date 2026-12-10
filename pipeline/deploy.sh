#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

GCP_PROJECT_ID="${GCP_PROJECT_ID:-lupacop-data}"
GCP_REGION="${GCP_REGION:-us-central1}"
AR_REPO="${AR_REPO:-lupacop}"
IMAGE_NAME="${IMAGE_NAME:-pipeline}"
IMAGE_TAG="${IMAGE_TAG:-latest}"
JOB_NAME="${JOB_NAME:-lupacop-daily-elt}"
SCHEDULER_NAME="${SCHEDULER_NAME:-lupacop-daily-elt-schedule}"
PIPELINE_SA_NAME="${PIPELINE_SA_NAME:-lupacop-pipeline-sa}"
SCHEDULER_SA_NAME="${SCHEDULER_SA_NAME:-lupacop-scheduler-sa}"
GCS_BUCKET="${GCS_BUCKET:-lupacop-data-raw}"
API_SECOPII="${API_SECOPII:-https://www.datos.gov.co/resource/jbjy-vk9h.json}"
BQ_RAW_DATASET="${BQ_RAW_DATASET:-raw}"
DBT_MAXIMUM_BYTES_BILLED="${DBT_MAXIMUM_BYTES_BILLED:-12884901888}"
EMBEDDINGS_MAX_BYTES_BILLED="${EMBEDDINGS_MAX_BYTES_BILLED:-5368709120}"
EMBEDDINGS_LIMIT="${EMBEDDINGS_LIMIT:-5000}"
SCHEDULE_CRON="${SCHEDULE_CRON:-0 5 * * *}"
TIME_ZONE="${TIME_ZONE:-America/Bogota}"
SOCRATA_APP_TOKEN_SECRET="${SOCRATA_APP_TOKEN_SECRET:-}"

PIPELINE_SA_EMAIL="${PIPELINE_SA_NAME}@${GCP_PROJECT_ID}.iam.gserviceaccount.com"
SCHEDULER_SA_EMAIL="${SCHEDULER_SA_NAME}@${GCP_PROJECT_ID}.iam.gserviceaccount.com"
IMAGE_BASE="${GCP_REGION}-docker.pkg.dev/${GCP_PROJECT_ID}/${AR_REPO}/${IMAGE_NAME}"
IMAGE_URI="${IMAGE_BASE}:${IMAGE_TAG}"

echo "==> Enabling required GCP APIs on ${GCP_PROJECT_ID}..."
APIS=(
  "artifactregistry.googleapis.com"
  "run.googleapis.com"
  "cloudscheduler.googleapis.com"
  "iam.googleapis.com"
  "logging.googleapis.com"
)
if [[ -n "${SOCRATA_APP_TOKEN_SECRET}" ]]; then
  APIS+=("secretmanager.googleapis.com")
fi
gcloud services enable "${APIS[@]}" --project="${GCP_PROJECT_ID}"

ensure_sa() {
  local sa_name="$1"
  local sa_email="$2"
  local display_name="$3"
  if gcloud iam service-accounts describe "${sa_email}" --project="${GCP_PROJECT_ID}" >/dev/null 2>&1; then
    echo "Service account ${sa_email} already exists."
    return 1
  else
    echo "Creating service account ${sa_email}..."
    gcloud iam service-accounts create "${sa_name}" \
      --project="${GCP_PROJECT_ID}" \
      --display-name="${display_name}"
    return 0
  fi
}

echo "==> Ensuring least-privilege service accounts..."
CREATED_SA=0
if ensure_sa "${PIPELINE_SA_NAME}" "${PIPELINE_SA_EMAIL}" "LupaCop Daily ELT Pipeline"; then
  CREATED_SA=1
fi
if ensure_sa "${SCHEDULER_SA_NAME}" "${SCHEDULER_SA_EMAIL}" "LupaCop Cloud Scheduler Job Invoker"; then
  CREATED_SA=1
fi
if [[ "${CREATED_SA}" -eq 1 ]]; then
  echo "Waiting 15s for IAM service account propagation..."
  sleep 15
fi

echo "==> Binding least-privilege IAM roles to ${PIPELINE_SA_EMAIL}..."
for role in "roles/bigquery.dataEditor" "roles/bigquery.jobUser"; do
  gcloud projects add-iam-policy-binding "${GCP_PROJECT_ID}" \
    --member="serviceAccount:${PIPELINE_SA_EMAIL}" \
    --role="${role}" \
    --condition=None \
    --quiet >/dev/null
done

gcloud storage buckets add-iam-policy-binding "gs://${GCS_BUCKET}" \
  --member="serviceAccount:${PIPELINE_SA_EMAIL}" \
  --role="roles/storage.objectAdmin" \
  --quiet >/dev/null

if [[ -n "${SOCRATA_APP_TOKEN_SECRET}" ]]; then
  gcloud secrets add-iam-policy-binding "${SOCRATA_APP_TOKEN_SECRET}" \
    --project="${GCP_PROJECT_ID}" \
    --member="serviceAccount:${PIPELINE_SA_EMAIL}" \
    --role="roles/secretmanager.secretAccessor" \
    --quiet >/dev/null
fi

echo "==> Ensuring Artifact Registry repository ${AR_REPO} in ${GCP_REGION}..."
if ! gcloud artifacts repositories describe "${AR_REPO}" \
  --project="${GCP_PROJECT_ID}" \
  --location="${GCP_REGION}" >/dev/null 2>&1; then
  gcloud artifacts repositories create "${AR_REPO}" \
    --project="${GCP_PROJECT_ID}" \
    --repository-format=docker \
    --location="${GCP_REGION}" \
    --description="LupaCop container images"
fi

echo "==> Applying Artifact Registry cleanup policy..."
gcloud artifacts repositories set-cleanup-policies "${AR_REPO}" \
  --project="${GCP_PROJECT_ID}" \
  --location="${GCP_REGION}" \
  --policy="${SCRIPT_DIR}/cleanup-policy.json"

echo "==> Building and pushing pipeline image ${IMAGE_URI}..."
gcloud auth configure-docker "${GCP_REGION}-docker.pkg.dev" --quiet
docker build -f "${REPO_ROOT}/pipeline/Dockerfile" -t "${IMAGE_URI}" "${REPO_ROOT}"
docker push "${IMAGE_URI}"

if git -C "${REPO_ROOT}" rev-parse --short HEAD >/dev/null 2>&1; then
  GIT_SHA="$(git -C "${REPO_ROOT}" rev-parse --short HEAD)"
  docker tag "${IMAGE_URI}" "${IMAGE_BASE}:${GIT_SHA}"
  docker push "${IMAGE_BASE}:${GIT_SHA}"
fi

echo "==> Deploying Cloud Run Job ${JOB_NAME} in ${GCP_REGION}..."
ENV_VARS="API_SECOPII=${API_SECOPII},GCP_PROJECT_ID=${GCP_PROJECT_ID},GOOGLE_CLOUD_PROJECT=${GCP_PROJECT_ID},GCP_REGION=${GCP_REGION},BQ_RAW_DATASET=${BQ_RAW_DATASET},GCS_BUCKET=${GCS_BUCKET},DBT_MAXIMUM_BYTES_BILLED=${DBT_MAXIMUM_BYTES_BILLED},EMBEDDINGS_MAX_BYTES_BILLED=${EMBEDDINGS_MAX_BYTES_BILLED}"

DEPLOY_ARGS=(
  run jobs deploy "${JOB_NAME}"
  --project="${GCP_PROJECT_ID}"
  --region="${GCP_REGION}"
  --image="${IMAGE_URI}"
  --service-account="${PIPELINE_SA_EMAIL}"
  --cpu=2
  --memory=4Gi
  --tasks=1
  --max-retries=2
  --task-timeout=30m
  --set-env-vars="${ENV_VARS}"
  --args="--source=contracts,--mode=incremental,--page-size=5000,--embeddings-limit=${EMBEDDINGS_LIMIT}"
)
if [[ -n "${SOCRATA_APP_TOKEN_SECRET}" ]]; then
  DEPLOY_ARGS+=(--set-secrets="SOCRATA_APP_TOKEN=${SOCRATA_APP_TOKEN_SECRET}:latest")
fi
gcloud "${DEPLOY_ARGS[@]}"

echo "==> Binding roles/run.invoker on ${JOB_NAME} to ${SCHEDULER_SA_EMAIL}..."
gcloud run jobs add-iam-policy-binding "${JOB_NAME}" \
  --project="${GCP_PROJECT_ID}" \
  --region="${GCP_REGION}" \
  --member="serviceAccount:${SCHEDULER_SA_EMAIL}" \
  --role="roles/run.invoker" \
  --quiet >/dev/null

JOB_RUN_URI="https://${GCP_REGION}-run.googleapis.com/apis/run.googleapis.com/v1/namespaces/${GCP_PROJECT_ID}/jobs/${JOB_NAME}:run"

echo "==> Configuring Cloud Scheduler job ${SCHEDULER_NAME} (${SCHEDULE_CRON} ${TIME_ZONE})..."
if gcloud scheduler jobs describe "${SCHEDULER_NAME}" \
  --project="${GCP_PROJECT_ID}" \
  --location="${GCP_REGION}" >/dev/null 2>&1; then
  gcloud scheduler jobs update http "${SCHEDULER_NAME}" \
    --project="${GCP_PROJECT_ID}" \
    --location="${GCP_REGION}" \
    --schedule="${SCHEDULE_CRON}" \
    --time-zone="${TIME_ZONE}" \
    --uri="${JOB_RUN_URI}" \
    --http-method=POST \
    --oauth-service-account-email="${SCHEDULER_SA_EMAIL}" \
    --attempt-deadline=30s
else
  gcloud scheduler jobs create http "${SCHEDULER_NAME}" \
    --project="${GCP_PROJECT_ID}" \
    --location="${GCP_REGION}" \
    --schedule="${SCHEDULE_CRON}" \
    --time-zone="${TIME_ZONE}" \
    --uri="${JOB_RUN_URI}" \
    --http-method=POST \
    --oauth-service-account-email="${SCHEDULER_SA_EMAIL}" \
    --attempt-deadline=30s
fi

echo "==> Deployment complete."
echo "    Job:       ${JOB_NAME} (${GCP_REGION})"
echo "    Scheduler: ${SCHEDULER_NAME} (${SCHEDULE_CRON} ${TIME_ZONE})"
