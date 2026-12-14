# SPDX-License-Identifier: BUSL-1.1
"""Verify canonical Pipecat pins in the public dashboard container package."""
import hashlib
import json
import re
import urllib.parse

import promote_dashboard_images as dashboard

PIN = "magic-cluster/apps/instances/pipecat/values.yaml"
WORKFLOW = "build-pipecat-image.yml"
TITLE = "MagicStick Pipecat"
PREFIX = dashboard.IMAGE + ":pipecat-sha-"
INITIAL = "ghcr.io/qualityminds/aippliance-magic-stick/pipecat:0.1.0"
SOURCE = r"[a-f0-9]{40}"
DIGEST = r"sha256:[a-f0-9]{64}"
PIN_PATTERN = re.escape(PREFIX) + "(" + SOURCE + ")@(" + DIGEST + ")"


def source_changed(paths):
    inputs = {".github/workflows/" + WORKFLOW, ".dockerignore", "LICENSE", "dashboard/apps/api/pipecat_contract.py",
              "LICENSING.md", "LICENSE-RELEASE.json", "THIRD_PARTY_NOTICES.md"}
    return any(path in inputs
               or (path.startswith("pipecat/") and path != "pipecat/README.md") for path in paths)


def pin(text):
    values = re.findall(r"^image: ([^\s]+)$", text, re.M)
    if len(values) != 1:
        raise dashboard.PromotionError("Expected exactly one Pipecat image reference.")
    match = re.fullmatch(PIN_PATTERN, values[0])
    if not match:
        raise dashboard.PromotionError("Pipecat requires a tested immutable image pin.")
    return match.groups()


def replacement(text, source, digest):
    if not re.fullmatch(SOURCE, source) or not re.fullmatch(DIGEST, digest):
        raise dashboard.PromotionError("Expected a full Pipecat source and SHA-256 digest.")
    values = list(re.finditer(r"^image: ([^\s]+)$", text, re.M))
    if len(values) != 1 or (values[0][1] != INITIAL and not re.fullmatch(PIN_PATTERN, values[0][1])):
        raise dashboard.PromotionError("The previous Pipecat reference is not canonical.")
    item = values[0]
    return text[:item.start(1)] + PREFIX + source + "@" + digest + text[item.end(1):]


def verify(source, digest, fetch=dashboard.registry_fetch):
    dashboard.verify_image_indexes(source, {"pipecat": (digest, TITLE)}, fetch=fetch)


def candidate(source, fetch=dashboard.registry_fetch):
    if not re.fullmatch(SOURCE, source):
        raise dashboard.PromotionError("Expected a full Pipecat image source revision.")
    url = "https://ghcr.io/token?" + urllib.parse.urlencode({
        "service": "ghcr.io", "scope": "repository:qualityminds/magicstick-dashboard:pull"})
    authorization = json.loads(fetch(url))
    token = authorization.get("token") if isinstance(authorization, dict) else None
    if not isinstance(token, str) or not token or "\r" in token or "\n" in token:
        raise dashboard.PromotionError("Pipecat is not anonymously readable.")
    raw = fetch(dashboard.REGISTRY + "/manifests/pipecat-sha-" + source, {
        "Authorization": "Bearer " + token,
        "Accept": "application/vnd.oci.image.index.v1+json, application/vnd.docker.distribution.manifest.list.v2+json"})
    digest = "sha256:" + hashlib.sha256(raw).hexdigest()
    verify(source, digest, fetch=fetch)
    return digest
