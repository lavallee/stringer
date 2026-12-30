# Multi-stage build for zero-config local or self-hosted Stringer.
# Build & run: docker compose up --build

FROM node:22-slim AS ui-build
WORKDIR /src/ui
COPY ui/package.json ui/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY ui/ ./
RUN npm run build

FROM python:3.12-slim AS runtime
WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends git curl ca-certificates && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

COPY pyproject.toml uv.lock README.md LICENSE THIRD_PARTY_NOTICES.md ./
COPY backend/ ./backend/
COPY --from=ui-build /src/web/index.html ./web/index.html

RUN uv sync --frozen --no-dev \
 && uv tool install flip-notebook \
 && /root/.local/bin/flip config init

ENV PATH="/root/.local/bin:/app/.venv/bin:${PATH}" \
    STRINGER_DESK="/data/desk" \
    STRINGER_CONFIG="/data/config" \
    STRINGER_HOST="0.0.0.0" \
    STRINGER_PORT="8896" \
    STRINGER_ADMIN_MODE="dev"

VOLUME ["/data"]
EXPOSE 8896

CMD ["stringer", "serve", "--host", "0.0.0.0", "--port", "8896"]
