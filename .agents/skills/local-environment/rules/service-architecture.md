---
title: Service Architecture Reference
category: Reference
tags: architecture, services, infrastructure
---

# Service Architecture Reference

The root Compose project (`polar`) provides shared infrastructure with host
ports. Each worktree runs its app containers in a `polar-app-<N>` project.

## Infrastructure services (project `polar`)

### db (PostgreSQL 18.6)
- Primary database. Reached at `db:5432` on the infrastructure network.
- Host port: 5432. Ports and credentials come from the root `.env`.
- One logical database per instance: `polar_dev_<N>`.
- Volume: `postgres18_data`. Health check: `pg_isready`.

### redis (Redis Alpine)
- Cache and job-queue backend at `redis:6379`.
- Host port: 6379. The host app uses DB 0 by default. Worktrees use index N,
  with index 100 for instance 0.
- Health check: `redis-cli ping`.

### minio (S3-compatible storage)
- File storage at `minio:9000` (container) or `localhost:9000` (host).
- Console at `localhost:9001` with credentials from the root `.env`.
- Per-instance buckets: `polar-s3-<N>`, `polar-s3-public-<N>`.
- Volume: `minio_data`.

### tinybird
- Analytics engine at `tinybird:7181` (admin `7182`). Token is auto-discovered
  from the running container on api startup.

## Application services (project `polar-app-<N>`)

### api (FastAPI backend)
- `python:3.14.6-slim` + uvicorn, hot-reload on.
- Host port: `8000` (instance 0) or `8100+N`.
- Healthcheck: `curl /healthz` (generous `start_period` covers first-boot sync +
  migrations + seed).
- Startup: `uv sync`, build email templates, bootstrap the database, run
  migrations, load seed data on first run.

### worker (background jobs)
- Same image as api. No host port.
- Dramatiq with the priority queues (`high_priority`, `medium_priority`,
  `low_priority`), hot-reload on.
- Waits for api before starting.

### web (Next.js frontend)
- `node:24.23.0-slim` + Turbopack, hot-reload on.
- Host port: `3000` (instance 0) or `3100+N`. Memory limit: 6 GB.
- Healthcheck via Node's built-in `fetch` (the image has no curl/wget).
- Waits for api to be **healthy** before starting (it proxies SSR to api).

## Optional monitoring (project `polar`, `--monitoring`)

- **prometheus** — metrics with one-day retention at `127.0.0.1:9090`.
- **grafana** — dashboards at `127.0.0.1:3001`. On first startup, sign in as
  `polar` with `GRAFANA_ADMIN_PASSWORD` from the root `.env`. Run
  `./dev/setup-environment` to generate it if missing.

## Container dependencies

```
minio-setup → minio (healthy)
api         → db, redis, MinIO buckets (provisioned by dev docker up)
worker      → api (started)
web         → api (healthy)
grafana     → prometheus
```

## Volume persistence

| Volume | Purpose |
|--------|---------|
| postgres18_data | Database (shared) |
| minio_data | Files (shared) |
| server_uv_cache | Python package cache |
| api_venv / worker_venv | Per-service virtualenv |
| pnpm_store | Node package store |
| web_node_modules | Frontend deps |
| web_next_cache | Build cache |

## Networking

API and worker join their per-instance bridge and the shared infrastructure
network (`polar_default` by default). Web joins its per-instance bridge, where
`http://api:8000` resolves to that worktree's API.
