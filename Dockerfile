# syntax=docker/dockerfile:1

# python:3.12-slim, pinned by digest. Dependabot proposes updates.
FROM python:3.12-slim@sha256:d348349087e79cfc52b4a3eda389c62ff9cee8f71f01cafb9e0f4e3e7eb70c14 AS build
WORKDIR /app
RUN pip install --no-cache-dir uv==0.14.0
COPY pyproject.toml uv.lock README.md LICENSE ./
# Dependencies first, so a code change does not reinstall them.
RUN uv sync --locked --no-dev --no-install-project
COPY src ./src
RUN uv sync --locked --no-dev --no-editable

FROM python:3.12-slim@sha256:d348349087e79cfc52b4a3eda389c62ff9cee8f71f01cafb9e0f4e3e7eb70c14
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
