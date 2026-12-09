# SPDX-License-Identifier: BUSL-1.1
"""Refuse to replace an installed KubeOpenCode catalog before decommissioning.

The previous revision still owns uninstall, routes and key revocation. This
check never changes resources, deletes CRDs, or touches workspace storage.
"""
import argparse
import json
import subprocess


RETIRED = "kubeopencode"
INSTANCE_CHART = "magic-cluster/apps/instances/" + RETIRED
FLUX_NAMESPACE = "flux-system"
APPLIANCE_NAMESPACE = "ai-system"


def objects(read, resource, namespace):
    crd = read("get", "customresourcedefinition", resource, "--ignore-not-found")
    if crd is None:
        return []  # Normal during a fresh installation.
    if crd.get("kind") != "CustomResourceDefinition" or crd.get("metadata", {}).get("name") != resource:
        raise ValueError("Unexpected resource definition.")
    result = read("-n", namespace, "get", resource)
    if not isinstance(result, dict) or not isinstance(result.get("items"), list):
        raise ValueError("Resource list unavailable.")
    if any(not isinstance(item, dict) or not isinstance(item.get("spec"), dict) for item in result["items"]):
        raise ValueError("Unexpected resource list.")
    return result["items"]


def blockers(read):
    pending = []
    for item in objects(read, "appliances.appliance.magicstick.dev", APPLIANCE_NAMESPACE):
        spec = item["spec"]
        module = (spec.get("modules") or {}).get(RETIRED) or {}
        if module.get("enabled") or (spec.get("instances") or {}).get(RETIRED):
            pending.append("saved appliance configuration")
            break
    if any(item["spec"].get("application") == RETIRED
           for item in objects(read, "appinstances.appliance.magicstick.dev", APPLIANCE_NAMESPACE)):
        pending.append("registered instances")
    if any(item["spec"].get("module") == RETIRED and item["spec"].get("enabled", True) is not False
           for item in objects(read, "moduleactivations.appliance.magicstick.dev", APPLIANCE_NAMESPACE)):
        pending.append("enabled module")
    if any(item.get("metadata", {}).get("name") == "app-" + RETIRED
           or str(item["spec"].get("path", "")).removeprefix("./") == "magic-cluster/apps/ai/" + RETIRED
           for item in objects(read, "kustomizations.kustomize.toolkit.fluxcd.io", FLUX_NAMESPACE)):
        pending.append("Flux module reconciliation")
    release_type = "helmreleases.helm.toolkit.fluxcd.io"
    if any(item.get("metadata", {}).get("name") == RETIRED
           for item in objects(read, release_type, FLUX_NAMESPACE)):
        pending.append("operator Helm release")
    if any(str((item["spec"].get("chart") or {}).get("spec", {}).get("chart", "")).removeprefix("./") == INSTANCE_CHART
           for item in objects(read, release_type, APPLIANCE_NAMESPACE)):
        pending.append("instance Helm releases")
    return pending


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kubectl", required=True)
    parser.add_argument("--subcommand", default="kubectl")
    parser.add_argument("--kubeconfig", required=True)
    args = parser.parse_args()
    command = [args.kubectl, *([args.subcommand] if args.subcommand else []),
               "--kubeconfig", args.kubeconfig, "--request-timeout=12s"]

    def read(*arguments):
        result = subprocess.run([*command, *arguments, "-o", "json"], capture_output=True,
                                text=True, timeout=16, check=True)
        return json.loads(result.stdout) if result.stdout.strip() else None

    try:
        pending = blockers(read)
    except (AttributeError, ValueError, OSError, subprocess.SubprocessError):
        parser.exit(1, "Could not verify retired service state; the Flux source was not advanced.\n")
    if pending:
        parser.exit(1, "Retire KubeOpenCode on the current revision before upgrading ("
                    + ", ".join(pending) + "). Back up workspaces, remove instances and disable the module.\n")
    print("Retired service preflight passed.")


if __name__ == "__main__":
    main()
