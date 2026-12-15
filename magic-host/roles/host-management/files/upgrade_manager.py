# SPDX-License-Identifier: BUSL-1.1
"""One reviewed maintenance boundary at a time; no migration is run on a timer."""
from pathlib import Path
import os
import re
import shutil
import subprocess
import time

import host_updates
import regression_guard as guard
import software_channel as software
from software_contract import digest, public_upgrade

JOURNAL = "upgrade-active.json"
NETWORK = "control-plane-network-migration.json"
MODELS = "modelactivations.appliance.magicstick.dev"
GIB = 1024 ** 3


def wait(check, timeout, reason):
    until = time.monotonic() + timeout
    while True:
        if check():
            return
        if time.monotonic() >= until:
            raise RuntimeError(reason)
        time.sleep(5)


def step(key, title, before, after, state, detail, *, reboot=False, backup=True, evidence=None):
    return dict(id=key, title=title, before=before, after=after, state=state,
                detail=detail, reboot=reboot, backup=backup, evidence=evidence)


def models(kube):
    result = {}
    for item in kube(["get", MODELS, "-n", "ai-system", "-o", "json"])["items"]:
        spec, meta = item["spec"], item["metadata"]
        if spec.get("type") == "external":
            continue
        result[meta["name"]] = dict(uid=meta["uid"], generation=meta["generation"],
                                    enabled=spec.get("enabled", True), deleting=bool(meta.get("deletionTimestamp")),
                                    spec=digest({k: v for k, v in spec.items() if k != "enabled"}),
                                    phase=item.get("status", {}).get("phase", ""))
    return result


def toggle(kube, name, model, enabled):
    # UID plus generation CAS: never claim a replacement or override a concurrent edit.
    patch = [{"op": "test", "path": "/metadata/uid", "value": model["uid"]},
             {"op": "test", "path": "/metadata/generation", "value": model["generation"]},
             {"op": "add", "path": "/spec/enabled", "value": enabled}]
    import json
    kube(["patch", MODELS, name, "-n", "ai-system", "--type=json", "-p", json.dumps(patch), "-o", "json"])


def park(kube, journal, save):
    for name, old in journal["models"].items():
        if old["enabled"]:
            journal["stopping"].append(name)
            save()  # write intent before each CAS, including the first
            toggle(kube, name, old, False)
    def stopped():
        live = models(kube)
        return (set(live) == set(journal["models"]) and all(
            not m["enabled"] and not m["deleting"] and m["phase"] in ("Stopped", "Disabled")
            and m["uid"] == journal["models"][n]["uid"]
            and m["generation"] == journal["models"][n]["generation"] + int(n in journal["stopping"])
            for n, m in live.items()))
    wait(stopped, 300, "The model controller has not confirmed all stops.")


def restore(kube, journal, save):
    for name in journal["stopping"]:
        old = journal["models"][name]
        model = models(kube).get(name)
        if (not model or model["deleting"] or model["uid"] != old["uid"] or model["spec"] != old["spec"]):
            raise RuntimeError("Model identity changed during maintenance.")
        delta = model["generation"] - old["generation"]
        if model["enabled"] and (delta == 0 or delta == 2 and name in journal["starting"]):
            continue
        if delta != 1 or model["enabled"]:
            raise RuntimeError("Model changed during maintenance; review before restarting.")
        if name not in journal["starting"]:
            journal["starting"].append(name)
            save()
        toggle(kube, name, model, True)
    def ready():
        live = models(kube)
        return all(name in live and live[name]["uid"] == journal["models"][name]["uid"]
                   and live[name]["enabled"] and live[name]["phase"] == "Ready"
                   for name in journal["stopping"])
    wait(ready, 900, "Previously running models did not return to Ready.")


def node(kube):
    nodes = kube(["get", "nodes", "-o", "json"])["items"]
    if len(nodes) != 1:
        raise RuntimeError("Maintenance requires a single node.")
    item = nodes[0]
    if (item["status"]["nodeInfo"]["bootID"] != host_updates.boot_id()
            or not any(c["type"] == "Ready" and c["status"] == "True" for c in item["status"]["conditions"])):
        raise RuntimeError("The local node is not ready on the current boot.")
    return item


def identity(kube, current):
    item = node(kube)
    return dict(nodeUid=item["metadata"]["uid"], bootId=host_updates.boot_id(),
                config=current["id"], commit=software.git_commit(current["checkout"]))


def recovery_steps(root, pending):
    if (root / NETWORK).exists():
        steps = [step("restore-network", "Restore previous network", "Pending", "Previous", "ready",
                      "Restore the recorded settings if either physical path or sign-in fails.", backup=False)]
        if software.read_json(root / NETWORK).get("phase") == "awaiting-verification":
            steps.insert(0, step("confirm-network", "Confirm LAN, Wi-Fi and mDNS", "Pending", "Verified", "ready",
                                 "Confirm only after testing local HTTPS and sign-in on each available link.", backup=False))
        return steps
    detail = ("Run sudo magicstick-upgrade-ubuntu at the console within 30 minutes of preparation. "
              "Verify recovery to cancel before starting or check the result after reboot."
              if pending["phase"] == "console" else
              "Recheck the recorded state and resume only owned models. No migration or reboot is repeated.")
    return [step("verify-recovery", "Verify recovery", pending["step"], "Health checks", "ready", detail, backup=False)]


def plan(root, current, kube, active):
    import upgrade_host
    import upgrade_database
    host = identity(kube, current)
    pending = software.read_json(root / JOURNAL)
    inventory = models(kube)
    if pending:
        steps = recovery_steps(root, pending)
    else:
        steps = []
        for key, title, probe in [
            ("packages-v1", "Ubuntu packages", upgrade_host.packages),
            ("hardware-v1", "Kernel and GPU drivers", upgrade_host.hardware),
            ("k3s-v1", "K3s control plane", upgrade_host.k3s),
            ("network-v1", "LAN, Wi-Fi and mDNS", upgrade_host.network),
            ("litellm-v1", "LiteLLM database", upgrade_database.inspect),
            ("ubuntu-lts-v1", "Ubuntu LTS", upgrade_host.ubuntu),
        ]:
            try:
                item = step(key, title, **probe(current, kube))
                if key in ("network-v1", "litellm-v1") and item["state"] == "ready" and (
                        root / "upgrade-receipts" / (key + ".json")).exists():
                    item.update(state="blocked", detail="A verified migration no longer matches this installation. "
                                "Review the previous result at the console before any further changes.")
                steps.append(item)
            except (OSError, KeyError, TypeError, ImportError, RuntimeError, ValueError, subprocess.SubprocessError):
                steps.append(step(key, title, "Unknown", "Review", "blocked",
                                  "Preflight could not verify this component. Check its local status."))
    free = shutil.disk_usage(root).free
    reason = ""
    if not active:
        reason = "Apply the software channel first, then check the installed version again."
    elif current["syncPath"] != "magic-cluster/flux/entrypoints/single-node":
        reason = "Only managed single-node appliances are supported."
    elif pending and any(host[k] != pending["host"][k] for k in ("commit", "config", "nodeUid")):
        reason = "Recovery belongs to a different source or node; use the local console."
    elif not pending:
        if free < 3 * GIB:
            reason = "Free at least 3 GiB on the host state volume."
        elif any(m["deleting"] or (m["phase"] != "Ready" if m["enabled"] else m["phase"] not in ("Stopped", "Disabled"))
                 for m in inventory.values()):
            reason = "Wait for local models to become ready or stop them normally."
        elif host_updates.SHUTDOWN_SCHEDULED.exists():
            reason = "A shutdown is already scheduled."
    if reason:
        for item in steps:
            if item["state"] == "ready":
                item.update(state="blocked", detail=reason)
    return dict(host=host, inventory=inventory, active=active, models=sum(m["enabled"] for m in inventory.values()),
                steps=steps, pending=digest(pending))


def enrich(preview, current, kube):
    active = (preview["channel"] == current["channel"] and
              preview["commit"] == software.git_commit(current["checkout"]))
    try:
        data = plan(software.STATE, current, kube, active)
    except (OSError, KeyError, TypeError, RuntimeError, ValueError, subprocess.SubprocessError):
        # A regular channel check remains available before the worker can inventory the device.
        data = dict(active=False, models=0, steps=[step("verify-recovery", "Upgrade inventory",
                    "Unknown", "Review", "blocked", "Check the local node and model controller, then check again.")])
    result = {**preview, "upgrade": public_upgrade(data), "upgradeDigest": digest(data)}
    result["id"] = digest(result)
    software.write_json(software.STATE / "software-preview.json", result)


def save_result(root, result, phase, message):
    result.update(phase=phase, message=message)
    software.write_json(root / "software-operation.json", result)


def run(request, lock, kube, current, preview):
    root = software.STATE
    data = plan(root, current, kube, True)
    if (digest(data) != preview.get("upgradeDigest") or data["host"]["commit"] != preview["commit"]
            or any(request[k] != data["host"][k] for k in ("nodeUid", "bootId"))):
        raise ValueError("Host, migration or model state changed. Check the installed version again.")
    selected = next((s for s in data["steps"] if s["id"] == request["upgradeStep"] and s["state"] == "ready"), None)
    if not selected:
        raise ValueError("This upgrade is no longer available.")
    pending = software.read_json(root / JOURNAL)
    guard.assert_idle(kube)
    if not pending:
        software.verify(preview["commit"], kube, timeout=60, expected_images=[i["image"] for i in preview["images"]])
        pending = dict(host=data["host"], step=selected["id"], target=selected, models=data["inventory"],
                       requestId=request["requestId"], stopping=[], starting=[], phase="prepared")
    (root / "software-preview.json").unlink(missing_ok=True)
    return perform(root, pending, selected["id"], request["operationUid"], kube, lock)


def perform(root, journal, action, operation, kube, lock):
    import upgrade_database
    import upgrade_host
    key = journal["step"]
    host = journal["host"]
    backup = root / "upgrade-recovery" / journal["requestId"]
    if not re.fullmatch("[a-f0-9]{32}", journal["requestId"]):
        raise RuntimeError("Invalid upgrade identity.")
    backup.mkdir(mode=0o700, parents=True, exist_ok=True)
    save = lambda: software.write_json(root / JOURNAL, journal)
    lease = guard.Reservation(guard.kube, duration=10800)
    try:
        # The network transition owns its own reservation through confirmation.
        if key != "network-v1":
            if journal.get("leaseUid"):
                lease.uid, lease.owner = journal["leaseUid"], journal["leaseOwner"]
                lease.renew()
                guard.assert_idle(kube)
            else:
                lease.acquire()
                journal.update(leaseUid=lease.uid, leaseOwner=lease.owner)
        save()
        if action == key:
            software.write_json(backup / "before.json", journal)
            park(kube, journal, save)
            guard.assert_idle(kube)
            journal["phase"] = "changing"
            save()
            if key == "network-v1":
                upgrade_host.transition("apply", host, lock, operation)
                return "Network checks passed on the host. Check the installed channel and confirm both links or restore."
            if key == "litellm-v1":
                upgrade_database.migrate(kube, host, backup, journal["target"]["evidence"])
            else:
                if upgrade_host.apply(key, journal, backup):
                    journal.update(phase="reboot", scheduled=time.time(), operation=operation)
                    save()
                    subprocess.run(["/usr/sbin/shutdown", "-r", "+1", "Reviewed appliance upgrade"], check=True, timeout=30)
                    return None  # only verification may resume, never another write or reboot
                if key == "ubuntu-lts-v1":
                    journal.update(phase="console", scheduled=time.time())
                    save()
                    return "Console prepared. Run sudo magicstick-upgrade-ubuntu within 30 minutes or verify recovery to cancel."
        elif action in ("confirm-network", "restore-network"):
            upgrade_host.transition("confirm" if action == "confirm-network" else "recover", host, lock, operation)
        elif action not in ("verify-recovery", "verify-boot"):
            raise RuntimeError("Invalid upgrade continuation.")
        guard.assert_idle(kube)
        if lease.uid:
            lease.renew()
        if node(kube)["metadata"]["uid"] != host["nodeUid"]:
            raise RuntimeError("Node identity changed during maintenance.")
        completed = journal["phase"] != "prepared" and action != "restore-network"
        if completed and key != "litellm-v1":
            completed = upgrade_host.verify(key, journal, backup, kube, action == "verify-recovery")
        software.verify(host["commit"], kube, timeout=600)
        restore(kube, journal, save)
        if completed and key == "litellm-v1":
            completed = upgrade_database.verify(kube, backup, journal["target"]["evidence"], action == "verify-recovery")
        journal.update(phase="verified" if completed else "restored", finished=int(time.time()))
        software.write_json(backup / "result.json", journal)
        if completed:
            software.write_json(root / "upgrade-receipts" / (key + ".json"),
                                dict(nodeUid=host["nodeUid"], commit=host["commit"], finished=journal["finished"],
                                     evidence=digest(journal["target"]), requestId=journal["requestId"]))
        (root / JOURNAL).unlink()
        if completed and key == "litellm-v1":
            smoke = software.read_json(backup / "smoke.json")
            return ("Gateway, schema, chat and streaming verified." if smoke.get("chatAndStream") else
                    "Gateway and schema verified. Chat and streaming not tested: no ready local KubeAI chat model.")
        return ("Upgrade step verified." if completed else "Previous state verified.") + " Check the channel for remaining steps."
    finally:
        lease.preserve = (root / JOURNAL).exists() and bool(journal.get("leaseUid"))
        lease.release()


def resume(request, lock, kube, previous):
    root = software.STATE
    pending = software.read_json(root / JOURNAL)
    current = software.read_json(root / "state.json").get("current") or {}
    if (pending.get("phase") != "reboot" or pending.get("operation") != request.get("operationUid")
            or request.get("operationUid") != current.get("operationUid") or current.get("phase") != "Applying"
            or pending.get("requestId") != request["requestId"] or pending["step"] != request.get("upgradeStep")
            or not 0 <= time.time() - pending["scheduled"] <= 1800):
        raise ValueError("This restart no longer matches an approved upgrade.")
    live = identity(kube, software.config())
    if (live["bootId"] == pending["host"]["bootId"]
            or any(live[k] != pending["host"][k] for k in ("commit", "config", "nodeUid"))):
        raise ValueError("The new boot or source could not be verified.")
    start = host_updates.process_start(os.getpid())
    if not start:
        raise RuntimeError("Unable to identify the verification service.")
    previous.update(pid=os.getpid(), processStart=start)
    save_result(root, previous, "Applying", "Verifying the new boot and restoring previously running models.")
    try:
        # Never pass the original step back to perform() after an interruption.
        message = perform(root, pending, "verify-boot", request["operationUid"], kube, lock)
    except Exception:
        save_result(root, previous, "Failed", "Restart verification failed. Check the installed channel for recovery.")
        raise
    save_result(root, previous, "Succeeded", message)
