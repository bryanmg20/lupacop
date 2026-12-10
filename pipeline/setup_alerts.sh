#!/usr/bin/env bash
set -euo pipefail

export CLOUDSDK_CORE_DISABLE_PROMPTS=1

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

GCP_PROJECT_ID="${GCP_PROJECT_ID:-lupacop-data}"
BILLING_ACCOUNT_ID="${BILLING_ACCOUNT_ID:-}"
ALERT_EMAIL="${ALERT_EMAIL:-bryanmontoyagalindo@gmail.com}"
CHANNEL_DISPLAY_NAME="${CHANNEL_DISPLAY_NAME:-LupaCop Pipeline Alerts Email}"
POLICY_DISPLAY_NAME="${POLICY_DISPLAY_NAME:-LupaCop Daily ELT Job Failure}"

if [[ -z "${BILLING_ACCOUNT_ID}" ]]; then
  RAW_BILLING="$(gcloud billing projects describe "${GCP_PROJECT_ID}" --format="value(billingAccountName)")"
  BILLING_ACCOUNT_ID="${RAW_BILLING#billingAccounts/}"
fi

if [[ -z "${BILLING_ACCOUNT_ID}" ]]; then
  echo "ERROR: Could not determine BILLING_ACCOUNT_ID for project ${GCP_PROJECT_ID}." >&2
  exit 1
fi

PROJECT_NUMBER="$(gcloud projects describe "${GCP_PROJECT_ID}" --format="value(projectNumber)")"
BILLING_CURRENCY="$(gcloud billing accounts describe "${BILLING_ACCOUNT_ID}" --format="value(currencyCode)")"
BILLING_CURRENCY="${BILLING_CURRENCY:-USD}"

if [[ -z "${BUDGET_AMOUNT:-}" ]]; then
  if [[ "${BILLING_CURRENCY}" == "COP" ]]; then
    BUDGET_AMOUNT="8500COP"
    BUDGET_DISPLAY_NAME="${BUDGET_DISPLAY_NAME:-LupaCop Monthly Budget (8,500 COP / ~2 USD)}"
  else
    BUDGET_AMOUNT="2${BILLING_CURRENCY}"
    BUDGET_DISPLAY_NAME="${BUDGET_DISPLAY_NAME:-LupaCop Monthly Budget (2 ${BILLING_CURRENCY})}"
  fi
else
  BUDGET_DISPLAY_NAME="${BUDGET_DISPLAY_NAME:-LupaCop Monthly Budget (${BUDGET_AMOUNT})}"
fi

echo "==> Enabling Cloud Monitoring and Billing Budgets APIs on ${GCP_PROJECT_ID}..."
gcloud services enable monitoring.googleapis.com billingbudgets.googleapis.com --project="${GCP_PROJECT_ID}"

echo "==> Ensuring email notification channel for ${ALERT_EMAIL}..."
CHANNEL_NAME="$(gcloud beta monitoring channels list \
  --project="${GCP_PROJECT_ID}" \
  --format="value(name,displayName,labels.email_address)" \
  | awk -F'\t' -v d="${CHANNEL_DISPLAY_NAME}" -v e="${ALERT_EMAIL}" '$2 == d && $3 == e {print $1; exit}')"

if [[ -z "${CHANNEL_NAME}" ]]; then
  CHANNEL_NAME="$(gcloud beta monitoring channels create \
    --project="${GCP_PROJECT_ID}" \
    --display-name="${CHANNEL_DISPLAY_NAME}" \
    --type=email \
    --channel-labels="email_address=${ALERT_EMAIL}" \
    --format="value(name)")"
  echo "Created notification channel: ${CHANNEL_NAME}"
else
  echo "Using existing notification channel: ${CHANNEL_NAME}"
fi

echo "==> Ensuring Cloud Monitoring alert policy '${POLICY_DISPLAY_NAME}'..."
EXISTING_POLICY="$(gcloud monitoring policies list \
  --project="${GCP_PROJECT_ID}" \
  --format="value(name,displayName)" \
  | awk -F'\t' -v d="${POLICY_DISPLAY_NAME}" '$2 == d {print $1; exit}')"

if [[ -z "${EXISTING_POLICY}" ]]; then
  POLICY_NAME="$(gcloud monitoring policies create \
    --project="${GCP_PROJECT_ID}" \
    --policy-from-file="${SCRIPT_DIR}/alert-policy.json" \
    --notification-channels="${CHANNEL_NAME}" \
    --format="value(name)")"
  echo "Created alert policy: ${POLICY_NAME}"
else
  POLICY_NAME="$(gcloud monitoring policies update "${EXISTING_POLICY}" \
    --project="${GCP_PROJECT_ID}" \
    --policy-from-file="${SCRIPT_DIR}/alert-policy.json" \
    --set-notification-channels="${CHANNEL_NAME}" \
    --format="value(name)")"
  echo "Updated alert policy: ${POLICY_NAME}"
fi

echo "==> Ensuring GCP Billing Budget '${BUDGET_DISPLAY_NAME}' (${BUDGET_AMOUNT})..."
EXISTING_BUDGET="$(gcloud billing budgets list \
  --billing-account="${BILLING_ACCOUNT_ID}" \
  --format="value(name,displayName)" \
  | awk -F'\t' -v d="${BUDGET_DISPLAY_NAME}" '$2 == d {print $1; exit}')"

if [[ -z "${EXISTING_BUDGET}" ]]; then
  BUDGET_NAME="$(gcloud billing budgets create \
    --billing-account="${BILLING_ACCOUNT_ID}" \
    --display-name="${BUDGET_DISPLAY_NAME}" \
    --budget-amount="${BUDGET_AMOUNT}" \
    --filter-projects="projects/${PROJECT_NUMBER}" \
    --threshold-rule=percent=0.5,basis=current-spend \
    --threshold-rule=percent=0.8,basis=current-spend \
    --threshold-rule=percent=1.0,basis=current-spend \
    --threshold-rule=percent=1.0,basis=forecasted-spend \
    --notifications-rule-monitoring-notification-channels="${CHANNEL_NAME}" \
    --format="value(name)")"
  echo "Created billing budget: ${BUDGET_NAME}"
else
  echo "Using existing billing budget: ${EXISTING_BUDGET}"
fi

echo "==> Alerting setup complete."
echo "    Channel: ${CHANNEL_NAME}"
echo "    Policy:  ${POLICY_NAME}"
echo "    Budget:  ${BUDGET_DISPLAY_NAME} (account ${BILLING_ACCOUNT_ID})"
