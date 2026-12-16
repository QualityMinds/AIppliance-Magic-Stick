# SPDX-License-Identifier: BUSL-1.1
"""Verify the shipped KubeAI Helm post-renderer against the published chart."""
import pathlib
import subprocess
import sys
import tempfile

import yaml


BASE = pathlib.Path(__file__).resolve().parents[1] / "base"


def main():
    spec = yaml.safe_load((BASE / "helmrelease.yaml").read_text())["spec"]
    values = spec["values"]
    if values["proxy"]["mode"] != "internal":
        raise ValueError("The restricted KubeAI manager requires the internal proxy")
    version = spec["chart"]["spec"]["version"]
    chart = sys.argv[1:] or ["kubeai", "--repo", "https://www.kubeai.org", "--version", version]
    rendered = subprocess.check_output(
        ["helm", "template", "kubeai", *chart, "--namespace", spec["targetNamespace"],
         "--values", "-", "--show-only", "templates/role.yaml"],
        text=True, input=yaml.safe_dump(values),
    )
    role = yaml.safe_load(rendered)
    if role["metadata"]["labels"]["helm.sh/chart"] != "kubeai-" + version:
        raise ValueError("Unexpected KubeAI chart")
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        (root / "role.yaml").write_text(rendered)
        renderer = spec["postRenderers"][0]["kustomize"]
        (root / "kustomization.yaml").write_text(yaml.safe_dump({
            "apiVersion": "kustomize.config.k8s.io/v1beta1", "kind": "Kustomization",
            "resources": ["role.yaml"], **renderer,
        }))
        result = yaml.safe_load(subprocess.check_output(["kubectl", "kustomize", tmp], text=True))
    expected = [r for r in role["rules"] if r.get("resources") != ["services"]]
    if len(expected) != len(role["rules"]) - 1 or result["rules"] != expected:
        raise ValueError("Expected only the new Service rule to be removed")
    for rule in expected:
        if set(rule.get("apiGroups", [])) & {"", "*"} and set(rule.get("resources", [])) & {"services", "*"}:
            raise ValueError("KubeAI must not manage Kubernetes Services in internal mode")
    print(f"KubeAI {version}: internal proxy, no Service permissions, {len(expected)} other rules preserved")


if __name__ == "__main__":
    main()
