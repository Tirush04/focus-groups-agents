# The whole app in one container (web page + API), for a public host. See docs/launch.md.
FROM node:24-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend ./
RUN npm run build

FROM python:3.13-slim
WORKDIR /srv
COPY backend/pyproject.toml ./
COPY backend/app ./app
RUN pip install --no-cache-dir . && useradd --create-home appuser && mkdir /data && chown appuser /data
COPY --from=web /web/dist ./web
USER appuser
ENV WEB_DIR=/srv/web DB_URL=sqlite:////data/focus.db PROVIDER=gemini PORT=8000
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn app.main:create_app --factory --host 0.0.0.0 --port $PORT --no-access-log"]
