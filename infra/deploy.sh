#!/usr/bin/env bash
# From a clean AWS account to a running system, one readable step at a time. Safe to run again: it only changes what changed.
#
#   aws login                                  # sign in through the browser (AWS CLI 2.32 or newer)
#   REGION=ap-south-1 infra/deploy.sh          # models from Amazon Bedrock
#
# With an OpenAI key instead of Bedrock:
#   export TF_VAR_openai_api_key=... TF_VAR_model=openai:gpt-6-luna TF_VAR_small_model=openai:gpt-6-luna TF_VAR_embedder=openai
#   REGION=ap-south-1 infra/deploy.sh
set -euo pipefail
cd "$(dirname "$0")/.."
REGION=${REGION:?Set REGION to the region your account may use, for example REGION=ap-south-1}
export AWS=${AWS:-aws} AWS_REGION=$REGION AWS_DEFAULT_REGION=$REGION AWS_PAGER=""
TAG=${TAG:-$(git rev-parse --short HEAD 2>/dev/null || date +%s)}
TF="terraform -chdir=infra"
say() { printf '\n\033[1m%s\033[0m\n' "$1"; }

say "1. Database"
infra/database.sh create

say "2. A place for the images"
$TF init -input=false >/dev/null
$TF apply -input=false -auto-approve -var region="$REGION" -var image_tag="$TAG" -target=aws_ecr_repository.app >/dev/null
REPO=$($TF output -raw repository)

say "3. Build and push both images ($TAG)"
$AWS ecr get-login-password | docker login --username AWS --password-stdin "${REPO%%/*}" >/dev/null
for target in api worker; do
  docker build --platform linux/arm64 --provenance=false --target $target -t "$REPO:$target-$TAG" . --quiet
  docker push --quiet "$REPO:$target-$TAG"
done

say "4. Database tables"
HOST=$($AWS rds describe-db-clusters --db-cluster-identifier "${NAME:-docintel}" --query 'DBClusters[0].Endpoint' --output text)
DATABASE_IAM=true EMBED_DIM=${EMBED_DIM:-512} ADMIN_DATABASE_URL="postgresql://postgres@$HOST:5432/postgres?sslmode=require" uv run docintel migrate

say "5. Everything else"
$TF apply -input=false -auto-approve -var region="$REGION" -var image_tag="$TAG"

say "Ready"
echo "Open:        $($TF output -raw url)"
echo "Access code: $($TF output -raw access_code)"
