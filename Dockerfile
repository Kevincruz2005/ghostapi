# One image with both halves: the backend also serves the built frontend.
FROM node:24-slim AS frontend
WORKDIR /app
RUN npm install --global pnpm@12
COPY frontend/package.json frontend/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY frontend/ ./
RUN pnpm build

FROM python:3.12-slim
RUN apt-get update \
  && apt-get install --yes --no-install-recommends ghostscript \
  && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:0.12 /uv /bin/uv
WORKDIR /app
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY backend/src ./src
RUN uv sync --locked --no-dev
COPY --from=frontend /app/dist ./frontend
RUN useradd --create-home ghostapi && mkdir /data && chown ghostapi /data
USER ghostapi
ENV PATH=/app/.venv/bin:$PATH GHOSTAPI_DATA=/data/ghostapi.db GHOSTAPI_FRONTEND=/app/frontend \
  GHOSTAPI_PRINTER_HOST=0.0.0.0
VOLUME /data
EXPOSE 8000 9100
HEALTHCHECK CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')"
CMD ["uvicorn", "--factory", "ghostapi.api:from_env", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
