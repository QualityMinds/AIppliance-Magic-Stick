#!/usr/bin/env bash
# SPDX-License-Identifier: BUSL-1.1
set -euo pipefail

case "${1:-}" in
  amd64|arm64) platform="linux/$1" ;;
  *) echo "Expected amd64 or arm64" >&2; exit 2 ;;
esac
base=magic-cluster/platform/ai/kubeai/base
image=$(python3 -c 'import sys, yaml; print(yaml.safe_load(open(sys.argv[1]))["spec"]["values"]["modelServers"]["VLLM"]["images"]["magicstick-vllm-cpu"])' "$base/helmrelease.yaml")
if [[ ! "$image" =~ ^vllm/vllm-openai-cpu:v([0-9]+\.[0-9]+\.[0-9]+)@sha256:[a-f0-9]{64}$ ]]; then
  echo "Expected an immutable official vLLM CPU pin" >&2
  exit 2
fi
version="${BASH_REMATCH[1]}"
docker pull --platform "$platform" "$image"
test "$(docker image inspect --format '{{.Os}}/{{.Architecture}}' "$image")" = "$platform"
docker run --rm --platform "$platform" --pull never --network none --read-only \
  --memory 2g --cpus 2 --pids-limit 256 --tmpfs /tmp:rw,exec,size=256m \
  --env HF_HUB_OFFLINE=1 --env TRANSFORMERS_OFFLINE=1 \
  --env PYTHONDONTWRITEBYTECODE=1 --env VLLM_CACHE_ROOT=/tmp/vllm \
  --env OMP_NUM_THREADS=2 \
  --mount "type=bind,source=$PWD/$base,target=/validation,readonly" \
  --mount "type=bind,source=$PWD/magic-cluster/platform/magicstick-operator/controller-configmap.yaml,target=/controller.yaml,readonly" \
  --entrypoint python3 "$image" /validation/verify_vllm_runtime.py \
  --controller-manifest /controller.yaml --expected-version "$version"
