FROM node:24-bookworm AS editor
ENV NEXT_TELEMETRY_DISABLED=1
WORKDIR /editor
RUN git init && git fetch --depth 1 https://github.com/pipecat-ai/pipecat-flows-editor.git 41921f0f8e04a43b558eb5f9b5ddefad76198193 && git checkout FETCH_HEAD
RUN sed -i '/reactStrictMode/a\  output: "export", trailingSlash: true,' next.config.ts && npm ci && npm run build

FROM node:24-bookworm AS ui
WORKDIR /ui
COPY pipecat/ui/ .
RUN npm ci && npx --no-install vite build

FROM python:3.12-slim AS runtime
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 HOME=/tmp NUMBA_CACHE_DIR=/tmp/numba HF_HUB_OFFLINE=1 LOGURU_LEVEL=WARNING
RUN apt-get update && apt-get install -y --no-install-recommends libsndfile1 libgomp1 && rm -rf /var/lib/apt/lists/*
COPY pipecat/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY --from=editor /editor/out/ static/
COPY --from=editor /editor/LICENSE static/flows-editor-license.txt
COPY --from=ui /ui/dist/ static/
COPY LICENSE LICENSING.md LICENSE-RELEASE.json THIRD_PARTY_NOTICES.md /usr/share/licenses/magicstick/
COPY --chown=65532:65532 pipecat/server.py pipecat/example.yaml ./
USER 65532:65532
FROM runtime AS verify
COPY --chown=65532:65532 pipecat/test_server.py ./
RUN --network=none timeout 60 python -m unittest test_server

FROM runtime
EXPOSE 8080
CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8080", "--no-proxy-headers"]
