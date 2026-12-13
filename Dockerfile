FROM node:24-bookworm-slim AS ui
WORKDIR /ui
COPY web/package*.json ./
RUN npm ci --no-fund --no-audit
COPY web/ ./
RUN npm run build
WORKDIR /connectors
COPY connectors/package*.json ./
RUN npm ci --ignore-scripts --no-fund --no-audit

FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1
RUN apt-get update && apt-get install -y --no-install-recommends libstdc++6 ca-certificates \
    && rm -rf /var/lib/apt/lists/* && useradd --create-home --uid 10001 euro
WORKDIR /srv
COPY requirements.txt ./
RUN pip install -r requirements.txt && pip check
COPY app/ ./app/
COPY --from=ui /usr/local/bin/node /usr/local/bin/node
COPY --from=ui /connectors/node_modules ./connectors/node_modules
COPY connectors/ ./connectors/
COPY migrations/ ./migrations/
COPY alembic.ini ./
COPY --from=ui /ui/dist ./web/dist/
RUN mkdir -p /srv/data && chown euro:euro /srv/data
USER euro
EXPOSE 8000
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--port","8000","--no-access-log"]
