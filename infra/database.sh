#!/usr/bin/env bash
# Create (or delete) the database. This is a script and not Terraform for one reason: the "express" setup, which needs no
# VPC and can sleep at zero cost, is not in the Terraform AWS provider yet (checked with version 6.75).
#
#   infra/database.sh create | settings | status | delete
set -euo pipefail
NAME=${NAME:-docintel}
AWS=${AWS:-aws}

case "${1:-status}" in
  create)
    if $AWS rds describe-db-clusters --db-cluster-identifier "$NAME" >/dev/null 2>&1; then echo "Database $NAME already exists"; else
      $AWS rds create-db-cluster --db-cluster-identifier "$NAME" --engine aurora-postgresql --with-express-configuration \
        --serverless-v2-scaling-configuration MinCapacity=0,MaxCapacity=2,SecondsUntilAutoPause=300 --tags Key=project,Value="$NAME" >/dev/null
      echo "Creating $NAME (sleeps after 5 quiet minutes, never larger than 2 ACU)"
    fi
    $AWS rds wait db-instance-available --db-instance-identifier "$NAME-instance-1"
    ;;
  settings)   # paste this into .env, and the program on your laptop uses the database on AWS
    HOST=$($AWS rds describe-db-clusters --db-cluster-identifier "$NAME" --query 'DBClusters[0].Endpoint' --output text)
    echo "DATABASE_IAM=true"
    echo "DATABASE_URL=postgresql://docintel_app@$HOST:5432/postgres?sslmode=require"
    echo "ADMIN_DATABASE_URL=postgresql://postgres@$HOST:5432/postgres?sslmode=require"
    ;;
  delete)
    $AWS rds delete-db-instance --db-instance-identifier "$NAME-instance-1" --skip-final-snapshot >/dev/null || true
    $AWS rds delete-db-cluster --db-cluster-identifier "$NAME" --skip-final-snapshot >/dev/null
    echo "Deleting $NAME"
    ;;
  status)
    $AWS rds describe-db-clusters --db-cluster-identifier "$NAME" --query 'DBClusters[0].{status:Status,host:Endpoint,size:ServerlessV2ScalingConfiguration}'
    ;;
esac
