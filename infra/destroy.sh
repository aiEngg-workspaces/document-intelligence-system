#!/usr/bin/env bash
# Remove everything, so that nothing can cost anything.
set -euo pipefail
cd "$(dirname "$0")/.."
REGION=${REGION:?Set REGION}
export AWS=${AWS:-aws} AWS_REGION=$REGION AWS_DEFAULT_REGION=$REGION AWS_PAGER=""
terraform -chdir=infra destroy -input=false -auto-approve -var region="$REGION" -var image_tag=none
infra/database.sh delete
