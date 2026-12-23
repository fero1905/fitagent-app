# Public deployment: builds the web app, then serves it together with the API.
FROM node:22-slim AS web
WORKDIR /src
COPY package.json package-lock.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund
COPY app.json tsconfig.json ./
COPY assets ./assets
COPY src ./src
RUN EXPO_PUBLIC_API_BASE_URL=/api CI=1 npx expo export --platform web --output-dir /src/dist

FROM python:3.12-slim
WORKDIR /srv
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend ./backend
COPY --from=web /src/dist ./dist
RUN useradd --create-home app
USER app
CMD ["sh", "-c", "uvicorn backend.app.site:site --host 0.0.0.0 --port ${PORT:-10000}"]
