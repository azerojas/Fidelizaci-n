FROM ghcr.io/astral-sh/uv:0.12.5@sha256:e85be844203885286c60ffad8a858d48afb6c5a5c237ca0e67f12e74b8f174b1 AS uv

FROM python:3.14-slim@sha256:6d1ef73b35eb9aa9e2e268517bc82e2e8ec7a74dbac397b46c70b020331084d0 AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY . .
RUN uv sync --locked --no-dev --no-editable --package engagement

FROM python:3.14-slim@sha256:6d1ef73b35eb9aa9e2e268517bc82e2e8ec7a74dbac397b46c70b020331084d0
RUN useradd --system --uid 10001 app && pip uninstall --yes --root-user-action=ignore pip
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
COPY services/engagement/alembic.ini ./
COPY services/engagement/migrations ./migrations
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 PORT=8080
USER 10001
CMD ["sh", "-c", "exec uvicorn --factory engagement.main:create_app --host 0.0.0.0 --port $PORT --no-server-header --timeout-keep-alive 75"]
