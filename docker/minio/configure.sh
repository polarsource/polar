#!/bin/bash

set -e

mc alias set polar "http://$MINIO_HOST:9000" "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD"
mc admin user add polar "$ACCESS_KEY" "$SECRET_ACCESS_KEY"
mc admin policy create polar polar-development "$POLICY_FILE"
if ! output=$(mc admin policy attach polar polar-development --user "$ACCESS_KEY" 2>&1); then
  case "$output" in
    *"policy change is already in effect"*) ;;
    *) printf '%s\n' "$output" >&2; exit 1 ;;
  esac
fi

create_buckets() {
  local private_bucket=$1 public_bucket=$2
  shift 2
  mc mb --ignore-existing "$@" "polar/$private_bucket"
  mc mb --ignore-existing "$@" "polar/$public_bucket"
  mc anonymous set download "polar/$public_bucket"
}

create_buckets "$BUCKET_NAME" "$PUBLIC_BUCKET_NAME" --with-versioning
if [ -n "${INSTANCE_BUCKET_NAME:-}" ]; then
  create_buckets "$INSTANCE_BUCKET_NAME" "$INSTANCE_PUBLIC_BUCKET_NAME"
fi
