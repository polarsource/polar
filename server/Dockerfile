# Shared tooling for the Render and Lambda builds.
FROM ghcr.io/astral-sh/uv:0.13.4 AS uv

# Keep the published containerboot helper; install client and daemon from release archives.
FROM tailscale/tailscale:v1.106.6 AS tailscale
ARG TARGETARCH
ARG TAILSCALE_VERSION
RUN version="${TAILSCALE_VERSION:?Set the TAILSCALE_VERSION build argument}" \
  && sed -i -e 's|^mozilla/emSign_ECC_Root_CA_-_G3.crt|!&|' \
    -e 's|^mozilla/Comodo_AAA_Services_root.crt|!&|' /etc/ca-certificates.conf \
  && update-ca-certificates \
  && wget -q "https://pkgs.tailscale.com/stable/tailscale_${version}_${TARGETARCH}.tgz" -O /tmp/tailscale.tgz \
  && tar xzf /tmp/tailscale.tgz --strip-components=1 -C /usr/local/bin \
    "tailscale_${version}_${TARGETARCH}/tailscale" \
    "tailscale_${version}_${TARGETARCH}/tailscaled" \
  && rm /tmp/tailscale.tgz

# Build the email renderer and backoffice assets with the same Node/pnpm setup.
FROM node:24.23.0-slim AS node-builder

ENV PNPM_HOME="/pnpm"
ENV PATH="$PNPM_HOME:$PATH"
RUN corepack enable
WORKDIR /app

FROM node-builder AS build-emails-bin

COPY emails/pnpm-lock.yaml emails/package.json emails/pnpm-workspace.yaml ./
RUN --mount=type=cache,target=/pnpm/store \
  pnpm install --frozen-lockfile --store-dir=/pnpm/store

COPY emails/src src/
COPY emails/tsconfig.json emails/tsdown.config.mjs ./
RUN pnpm run build

FROM node-builder AS build-backoffice

COPY polar/backoffice/pnpm-lock.yaml polar/backoffice/package.json polar/backoffice/pnpm-workspace.yaml ./
RUN --mount=type=cache,target=/pnpm/store \
  pnpm install --frozen-lockfile --store-dir=/pnpm/store

COPY polar/backoffice/ .
RUN pnpm run build

# Deployment builds refresh IPInfo; font URLs and checksums are version-pinned.
FROM alpine:3.21 AS download-ipinfo

RUN apk add --no-cache ca-certificates curl jq
RUN sed -i -e 's|^mozilla/emSign_ECC_Root_CA_-_G3.crt|!&|' /etc/ca-certificates.conf \
  && update-ca-certificates

COPY --chmod=755 docker/download_ipinfo.sh /usr/local/bin/download-ipinfo
RUN --mount=type=secret,id=IPINFO_ACCESS_TOKEN download-ipinfo

FROM alpine:3.21 AS download-cjk-fonts

RUN apk add --no-cache ca-certificates curl
RUN sed -i -e 's|^mozilla/emSign_ECC_Root_CA_-_G3.crt|!&|' /etc/ca-certificates.conf \
  && update-ca-certificates

COPY --chmod=755 docker/download_cjk_fonts.sh /usr/local/bin/download-cjk-fonts
RUN download-cjk-fonts

# Caddy needs the Cloudflare module to issue certificates through DNS challenges.
FROM caddy:2.11.4-builder AS build-backoffice-proxy
RUN sed -i -e 's|^mozilla/emSign_ECC_Root_CA_-_G3.crt|!&|' /etc/ca-certificates.conf \
  && update-ca-certificates \
  && xcaddy build v2.11.4 --with github.com/caddy-dns/cloudflare@v0.2.4
RUN setcap -r /usr/bin/caddy

# Render backend image, also used by the private backoffice.
FROM --platform=$BUILDPLATFORM python:3.14.6-slim AS production

LABEL org.opencontainers.image.source=https://github.com/polarsource/polar \
  org.opencontainers.image.description="Polar" \
  org.opencontainers.image.licenses=Apache-2.0

COPY --from=uv /uv /uvx /bin/
COPY --from=tailscale /usr/local/bin/tailscaled /usr/local/bin/tailscale /usr/local/bin/containerboot /usr/local/bin/
COPY --from=build-backoffice-proxy /usr/bin/caddy /usr/local/bin/caddy

# Empty PYTHONTZPATH makes zoneinfo use the tzdata package pinned in uv.lock
ENV PYTHONUNBUFFERED=1 \
  PYTHONTZPATH="" \
  UV_COMPILE_BYTECODE=1 \
  UV_LINK_MODE=copy \
  UV_NO_SYNC=1 \
  PATH="/root/.local/bin:$PATH"

WORKDIR /app/server

RUN --mount=type=bind,source=uv.lock,target=uv.lock \
  --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
  --mount=type=bind,source=packages,target=packages \
  --mount=type=bind,source=services,target=services \
  --mount=type=cache,target=/root/.cache/uv \
  apt-get update \
  && apt-get install -y build-essential ca-certificates curl git libpq5 \
  && sed -i -e 's|^mozilla/emSign_ECC_Root_CA_-_G3.crt|!&|' \
    -e 's|^mozilla/Comodo_AAA_Services_root.crt|!&|' /etc/ca-certificates.conf \
  && update-ca-certificates \
  && uv sync --no-group dev --frozen --no-editable --package event-mover --no-install-package polar \
  && uv tool install tinybird --python 3.13 \
  && apt-get autoremove -y build-essential git \
  && rm -rf /var/lib/apt/lists/*

# Copy build artifacts in their own layers before the source, so they keep their
# digests and are not re-uploaded when only the source changes.
COPY --from=download-ipinfo /data /data
COPY --from=download-cjk-fonts /fonts/ /app/server/polar/invoice/fonts/
COPY --from=build-emails-bin /app/bin/react-email-pkg /app/server/
COPY --from=build-backoffice /app/static /app/server/polar/backoffice/static
COPY . /app/server/
RUN --mount=type=cache,target=/root/.cache/uv uv pip install --no-deps --editable .
COPY --from=repo /security.txt /app/security.txt

ARG RELEASE_VERSION
ENV RELEASE_VERSION=${RELEASE_VERSION} \
  POLAR_EMAIL_RENDERER_BINARY_PATH=/app/server/react-email-pkg \
  POLAR_IP_GEOLOCATION_DATABASE_DIRECTORY_PATH=/data \
  POLAR_IP_GEOLOCATION_DATABASE_NAME=country_asn.mmdb

CMD ["uv", "run", "gunicorn", "polar.app:app", "-c", "python:polar.gunicorn", \
  "--worker-class", "polar.gunicorn.UvicornWorker", "--preload", \
  "--bind", "0.0.0.0:10000", "--keep-alive", "5", \
  "--max-requests", "50000", "--max-requests-jitter", "10000", \
  "--graceful-timeout", "35", "--timeout", "90"]

FROM public.ecr.aws/lambda/python:3.14 AS lambda-base

ARG DNF_REFRESH_DATE
RUN dnf upgrade -y --releasever=latest \
  && dnf clean all \
  && rm /usr/local/bin/aws-lambda-rie

RUN trust extract --overwrite --format=pem-bundle \
    --filter='pkcs11:object=Comodo%20AAA%20Services%20root;type=cert' \
    /etc/pki/ca-trust/source/blocklist/Comodo_AAA_Services_root.pem \
  && trust extract --overwrite --format=pem-bundle \
    --filter='pkcs11:object=emSign%20ECC%20Root%20CA%20-%20G3;type=cert' \
    /etc/pki/ca-trust/source/blocklist/emSign_ECC_Root_CA_-_G3.pem \
  && update-ca-trust

# Compile dependencies on Amazon Linux to match the Lambda runtime.
FROM lambda-base AS lambda-build

COPY --from=uv /uv /uvx /bin/

ENV PYTHONUNBUFFERED=1 \
  UV_COMPILE_BYTECODE=1 \
  UV_LINK_MODE=copy \
  UV_NO_SYNC=1

WORKDIR /app/server

RUN --mount=type=bind,source=uv.lock,target=uv.lock \
  --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
  --mount=type=bind,source=packages,target=packages \
  --mount=type=bind,source=services,target=services \
  --mount=type=cache,target=/root/.cache/uv \
  dnf install -y gcc gcc-c++ git make \
  && uv sync --no-group dev --frozen --no-editable --no-install-project \
  && dnf clean all

# Lambda worker image, with dependencies but without the build toolchain.
FROM lambda-base AS lambda

COPY --from=lambda-build /app/server/.venv /app/server/.venv
COPY --from=download-ipinfo /data /data
COPY --from=download-cjk-fonts /fonts/ /app/server/polar/invoice/fonts/
COPY --from=build-emails-bin /app/bin/react-email-pkg /app/server/
COPY --from=build-backoffice /app/static /app/server/polar/backoffice/static
COPY . /app/server/

# Lambda's filesystem is read-only, so without precompiled bytecode every cold start recompiles polar/.
RUN python3 -m compileall -q -j 0 --invalidation-mode unchecked-hash /app/server/polar

COPY --from=tailscale /usr/local/bin/tailscaled /usr/local/bin/tailscale /var/runtime/

WORKDIR /app/server

RUN mkdir -p /var/run /var/cache /var/lib /var/task \
  && rm -rf /var/run/tailscale /var/cache/tailscale /var/lib/tailscale /var/task/tailscale \
  && ln -s /tmp/tailscale /var/run/tailscale \
  && ln -s /tmp/tailscale /var/cache/tailscale \
  && ln -s /tmp/tailscale /var/lib/tailscale \
  && ln -s /tmp/tailscale /var/task/tailscale

COPY docker/export_lambda_secrets.py /var/runtime/export-secrets.py
COPY --chmod=755 docker/run_lambda_worker.sh /var/runtime/polar-bootstrap

ARG RELEASE_VERSION
ENV RELEASE_VERSION=${RELEASE_VERSION} \
  LAMBDA_TASK_ROOT=/app/server \
  PATH="/app/server/.venv/bin:$PATH" \
  PYTHONPATH="/app/server:/app/server/.venv/lib/python3.14/site-packages" \
  PYTHONTZPATH="" \
  POLAR_EMAIL_RENDERER_BINARY_PATH=/app/server/react-email-pkg \
  POLAR_IP_GEOLOCATION_DATABASE_DIRECTORY_PATH=/data \
  POLAR_IP_GEOLOCATION_DATABASE_NAME=country_asn.mmdb

ENTRYPOINT ["/var/runtime/polar-bootstrap"]
CMD ["polar.worker.aws_lambda.handler"]
