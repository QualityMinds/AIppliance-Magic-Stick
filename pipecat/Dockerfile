FROM node:24-bookworm AS editor
ENV NEXT_TELEMETRY_DISABLED=1
WORKDIR /editor
RUN git init && git fetch --depth 1 https://github.com/pipecat-ai/pipecat-flows-editor.git 41921f0f8e04a43b558eb5f9b5ddefad76198193 && git checkout FETCH_HEAD
COPY pipecat/editor/instance.patch /tmp/instance.patch
RUN git apply /tmp/instance.patch && npm ci
COPY pipecat/editor/InstanceFlow.ts components/
COPY pipecat/examples/ examples/
RUN node -e "const fs=require('node:fs');const defaults=require('./examples/variables.json');const bundle=Object.fromEntries(fs.readdirSync('public/examples').filter(f=>f.endsWith('.yaml')).map(f=>{const id=f.slice(0,-5);return [id,{handlers:fs.readFileSync('examples/'+id+'.py','utf8'),variables:defaults[id]||{}}]}));fs.writeFileSync('components/flow-examples.json',JSON.stringify(bundle))"
COPY pipecat/example.yaml /tmp/example.yaml
RUN node -e "const fs=require('node:fs'); fs.writeFileSync('components/instance-example.json',JSON.stringify(fs.readFileSync('/tmp/example.yaml','utf8')))" \
    && npm run build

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
COPY --from=editor /editor/node_modules/monaco-editor/min/vs/ static/monaco/vs/
COPY --from=editor /editor/node_modules/monaco-editor/LICENSE static/monaco-license.txt
COPY --from=editor /editor/node_modules/monaco-editor/ThirdPartyNotices.txt static/monaco-notices.txt
COPY --from=editor /editor/LICENSE static/flows-editor-license.txt
COPY --from=ui /ui/dist/ static/
COPY LICENSE LICENSING.md LICENSE-RELEASE.json THIRD_PARTY_NOTICES.md /usr/share/licenses/magicstick/
COPY --chown=65532:65532 pipecat/server.py pipecat/example.yaml ./
COPY dashboard/apps/api/pipecat_contract.py pipecat/flow_runtime.py pipecat/sandbox.py ./
USER 65532:65532
FROM runtime AS verify
COPY --chown=65532:65532 pipecat/test_server.py pipecat/test_flows.py ./
COPY pipecat/examples/ examples/
RUN --network=none timeout 60 python -m unittest test_server test_flows

FROM runtime
EXPOSE 8080
CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8080", "--no-proxy-headers"]
