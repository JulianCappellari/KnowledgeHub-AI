FROM node:24.21.0-bookworm-slim AS web
WORKDIR /web
COPY apps/web/package*.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund
COPY apps/web/ ./
ENV NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM python:3.12.16-slim-bookworm
RUN groupadd --gid 10001 knowledgehub && useradd --uid 10001 --gid 10001 knowledgehub \
  && install -d -o knowledgehub -g knowledgehub /data
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_DISABLE_PIP_VERSION_CHECK=1
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY apps/api apps/api
COPY apps/__init__.py apps/__init__.py
COPY apps/worker apps/worker
COPY migrations migrations
COPY prompts prompts
COPY evals evals
COPY --from=web /web/out apps/web/out
USER 10001:10001
CMD ["python", "-m", "uvicorn", "apps.api.app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
