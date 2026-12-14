#!/usr/bin/env bash
# SPDX-License-Identifier: BUSL-1.1
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
image="${1:?Expected a local Pipecat image reference}"
arch="${2:?Expected the native architecture}"
source="${3:?Expected the source revision}"
[[ "$arch" = amd64 || "$arch" = arm64 ]]
[[ "$source" =~ ^[0-9a-f]{40}$ ]]
[[ "$(docker info --format '{{.Architecture}}')" =~ ^(x86_64|amd64)$ && "$arch" = amd64 ||
   "$(docker info --format '{{.Architecture}}')" =~ ^(aarch64|arm64)$ && "$arch" = arm64 ]]

docker buildx build --platform "linux/$arch" --load --provenance=false \
  --label "org.opencontainers.image.source=https://github.com/QualityMinds/AIppliance-Magic-Stick" \
  --label "org.opencontainers.image.revision=$source" \
  --label "org.opencontainers.image.title=MagicStick Pipecat" \
  --file "$root/pipecat/Dockerfile" --tag "$image" "$root"
[[ "$(docker image inspect --format '{{.Os}}/{{.Architecture}}' "$image")" = "linux/$arch" ]]
docker run --rm --network none --read-only --tmpfs /tmp:rw,noexec,nosuid,size=64m \
  --mount "type=bind,source=$root/pipecat/test_server.py,target=/app/test_server.py,readonly" \
  --mount "type=bind,source=$root/pipecat/test_flows.py,target=/app/test_flows.py,readonly" \
  --mount "type=bind,source=$root/pipecat/examples,target=/app/examples,readonly" \
  "$image" timeout 60 python -B -m unittest -v test_server test_flows
