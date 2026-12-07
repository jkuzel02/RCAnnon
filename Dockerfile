# syntax=docker/dockerfile:1

FROM python:3.14-slim-bookworm AS builder

COPY --from=ghcr.io/astral-sh/uv:0.11.7 /uv /uvx /bin/

WORKDIR /app

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

COPY pyproject.toml uv.lock README.md .python-version ./
COPY src ./src

RUN uv sync --locked --no-dev --no-editable


FROM python:3.14-slim-bookworm AS runtime

ARG RCANNON_UID=10001
ARG RCANNON_GID=10001

RUN groupadd --gid "${RCANNON_GID}" rcannon \
    && useradd --uid "${RCANNON_UID}" --gid "${RCANNON_GID}" \
       --create-home --shell /usr/sbin/nologin rcannon

WORKDIR /app

COPY --from=builder --chown=rcannon:rcannon /app/.venv /app/.venv
COPY --from=builder --chown=rcannon:rcannon --chmod=0644 /app/src/rcannon/logging.json /app/logging.json

ENV PATH="/app/.venv/bin:${PATH}" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    RCANNON_ENABLE_LOCAL_MCP=false \
    RCANNON_KUBECONFIG_FILE=/etc/rcannon/kubeconfig \
    UVICORN_LOG_CONFIG=/app/logging.json

USER rcannon

EXPOSE 8000

CMD ["uvicorn", "rcannon.server:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-proxy-headers"]
