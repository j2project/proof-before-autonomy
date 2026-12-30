# syntax=docker/dockerfile:1

# python:3.12-slim, pinned by digest. Dependabot proposes updates.
FROM python:3.15-slim@sha256:0f67aa500f18586fe4e9bb124c4431661e28e5254fddab76027fc8b8fc751b8a AS build
WORKDIR /app
RUN pip install --no-cache-dir uv==0.14.0
COPY pyproject.toml uv.lock README.md LICENSE ./
# Dependencies first, so a code change does not reinstall them.
RUN uv sync --locked --no-dev --no-install-project
COPY src ./src
RUN uv sync --locked --no-dev --no-editable

FROM python:3.15-slim@sha256:0f67aa500f18586fe4e9bb124c4431661e28e5254fddab76027fc8b8fc751b8a
WORKDIR /app
RUN useradd --system --uid 10001 --no-create-home app \
  && install --directory --owner=app /var/lib/pba
COPY --from=build /app/.venv ./.venv
COPY data ./data
COPY prompts ./prompts
ENV PATH="/app/.venv/bin:$PATH" \
    PBA_HOME=/app \
    PBA_DATABASE_URL=sqlite:////var/lib/pba/demo.db \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
USER 10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=2)"]
CMD ["proof-before-autonomy", "serve", "--host", "0.0.0.0"]
