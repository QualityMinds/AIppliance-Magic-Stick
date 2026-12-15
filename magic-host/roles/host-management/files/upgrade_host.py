# SPDX-License-Identifier: BUSL-1.1
"""Reviewed single-node host maintenance adapters. No remote commands from plans."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import sqlite3
import subprocess
import sys
import urllib.request

import host_updates
import software_channel as software
from upgrade_manager import GIB, node, wait

K3S = Path("/usr/local/bin/k3s")
SERVER = Path("/var/lib/rancher/k3s/server")
# GitHub release asset SHA-256, in amd64, arm64 order. Never follow a moving channel.
RELEASES = {
    "v1.34.10+k3s1": ("e63a3511b2603fd1436a1ea8d228348a3b47334b45024801d41a8c0e2d22e8c4",
                       "e96eb8b095600cb790f776ae3c619d266ad83a3c3d7b56166f8f2605ca898d65"),
    "v1.35.8+k3s1": ("12f81c9bb5b71e098a4f7a2d187e350902a9339a6c3d5e56c20a03f7a417e07f",
                      "898476e008704289382377ef19946f23b511cf2678042cb5c8aef991e64f840a"),
    "v1.36.4+k3s1": ("835873f37245fc615f547a2fe2af9402a347875f13fa64a1f136de644955ea3f",
                      "c920706346d5ad4e5cd3c7bf1bb09ce71ebe07fec829e513e40f1caf98aed8bb"),
}
TARGET = list(RELEASES)[-1]


def output(*args, timeout=60):
    return subprocess.run(args, check=True, capture_output=True, timeout=timeout,
                          text=True, env={**software.ENV, "DEBIAN_FRONTEND": "noninteractive"}).stdout.strip()


def sha(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def k3s_path(version):
    def parts(v):
        match = re.fullmatch(r"v1\.(\d+)\.(\d+)\+k3s(\d+)", v)
        if not match:
            raise ValueError("Not a stock K3s version.")
        return tuple(map(int, match.groups()))
    current = parts(version)
    if current > parts(TARGET) or current[0] < parts(next(iter(RELEASES)))[0] - 1:
        raise ValueError("No reviewed K3s upgrade path.")
    hops = [v for v in RELEASES if parts(v) > current]
    for v in hops:
        if parts(v)[0] > current[0] + 1:
            raise ValueError("No approved intermediate release.")
        current = parts(v)
    return hops


def k3s(current, kube):
    version = node(kube)["status"]["nodeInfo"]["kubeletVersion"]
    hops = k3s_path(version)
    if not hops:
        return dict(before=version, after=TARGET, state="current", detail="Already on the installer version.")
    db = SERVER / "db"
    if (platform.machine() not in ("x86_64", "aarch64") or not (db / "state.db").is_file()
            or (db / "etcd").exists() or not (SERVER / "token").is_file() or K3S.is_symlink()
            or output(K3S, "--version").split()[2] != version
            or "argv[]=/usr/local/bin/k3s server ;" not in output("systemctl", "show", "k3s", "-p", "ExecStart", "--value")
            or "datastore-endpoint" in Path("/etc/rancher/k3s/config.yaml").read_text()
            or any("datastore-endpoint" in p.read_text() for p in Path("/etc/rancher/k3s/config.yaml.d").glob("*.yaml"))
            or shutil.disk_usage(K3S.parent).free < GIB
            or shutil.disk_usage(software.STATE).free < 2 * GIB + sum(p.stat().st_size for p in db.rglob("*"))):
        raise RuntimeError("Not a supported SQLite host.")
    return dict(before=version, after=TARGET, state="ready", evidence=hops,
                detail="Stop K3s, back up SQLite, token and binary. Verify after each hop: " + ", ".join(hops))


def control():
    sys.path.insert(0, "/usr/local/lib/magicstick/k3s")
    import control_plane_maintenance
    return control_plane_maintenance


def missing_ethernet():
    """Suggest the first-install defaults, but never write Netplan outside its timed trial."""
    import ethernet_defaults as defaults
    import network_config as config
    if config.command(["systemctl", "is-active", "systemd-networkd"]).strip() != "active":
        raise RuntimeError("Review network management at the console.")
    effective, _, _ = config.configuration()
    routes = json.loads(config.command(["ip", "-j", "-4", "route", "show", "default"]))
    ports = []
    for name, mac in defaults.physical_ethernet():
        suggested = defaults.ethernet_overlay(effective, [(name, mac)], routes)
        if suggested:
            port, = suggested["network"]["ethernets"].values()
            ports.append(f"{name} (metric {port['dhcp4-overrides']['route-metric']})")
    return ports


def network(current, kube, *, check_ports=True):
    worker = control()
    paths = worker.TARGETS.values()
    if all(p.is_file() for p in paths) and worker.network.read_state() == "ready":
        if not worker.verify_gateway(kube, True, ""):
            raise RuntimeError("Check the identity gateway.")
        if check_ports:
            missing = missing_ethernet()
            if missing:
                return dict(before="Unconfigured Ethernet", after="DHCP", state="guided",
                            detail="System / Settings / Network: try DHCP on " + missing[0] +
                            ". Check the link and confirm within 3 minutes or it reverts. Check again for other ports.",
                            evidence=missing)
        return dict(before="Link independent", after="Link independent", state="current",
                    detail="Internal routing and gateway verified. Check mDNS on the physical links separately.")
    if any(p.exists() for p in paths) or not worker.release.qualified_pins(Path(current["checkout"])):
        raise RuntimeError("Incomplete network profile or unmatched discovery images.")
    item = node(kube)
    worker.verify_stock(item)
    return dict(before="Physical address", after="Link independent", state="ready",
                detail="Keep console access. Verify LAN, Wi-Fi, mDNS and sign-in after the change or restore the previous settings.",
                evidence=worker.migration.ipv4_node_address(item))


def transition(action, host, lock, operation):
    control().maintenance(action, host["nodeUid"], lock, operation_uid=operation)


def download(version, directory):
    arch = {"x86_64": 0, "aarch64": 1}[platform.machine()]
    expected = RELEASES[version][arch]
    name = ("k3s", "k3s-arm64")[arch]
    target = directory / version
    url = f"https://github.com/k3s-io/k3s/releases/download/{version.replace('+', '%2B')}/{name}"
    with urllib.request.urlopen(url, timeout=90) as response, target.open("xb") as handle:
        for chunk in iter(lambda: response.read(1024 * 1024), b""):
            if handle.tell() + len(chunk) > 512 * 1024 * 1024:
                raise RuntimeError("Unexpected K3s asset size.")
            handle.write(chunk)
    if sha(target) != expected:
        raise RuntimeError("K3s asset failed digest verification.")
    return target


def backup_sqlite(backup):
    for source in [SERVER / "token", K3S]:
        target = backup / source.name
        shutil.copy2(source, target)
        if not target.stat().st_size or sha(source) != sha(target):
            raise RuntimeError("K3s backup did not verify.")
    shutil.copytree(SERVER / "db", backup / "db")
    with closing(sqlite3.connect((backup / "db/state.db").as_uri() + "?mode=ro", uri=True)) as db:
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise RuntimeError("K3s SQLite backup did not verify.")
    os.sync()


def upgrade_k3s(journal, backup):
    from regression_guard import kube
    versions = k3s_path(journal["target"]["before"])
    if not versions or versions != journal["target"]["evidence"]:
        raise RuntimeError("Unreviewed upgrade path.")
    assets = [(v, download(v, backup)) for v in versions]
    worker = control()
    from regression_guard import assert_idle
    for i, (version, asset) in enumerate(assets):
        assert_idle(kube)
        current = node(kube)
        if (current["metadata"]["uid"] != journal["host"]["nodeUid"]
                or current["status"]["nodeInfo"]["kubeletVersion"] != (versions[i-1] if i else journal["target"]["before"])):
            raise RuntimeError("K3s source changed.")
        worker.assert_models_idle(kube)
        staging = K3S.with_name(".k3s-" + journal["requestId"])
        with staging.open("xb") as out, asset.open("rb") as stream:
            shutil.copyfileobj(stream, out)
            os.fchmod(out.fileno(), 0o755)
            os.fsync(out.fileno())
        if sha(staging) != sha(asset):
            raise RuntimeError("K3s staging verification failed.")
        worker.stop()
        try:
            if i == 0:
                backup_sqlite(backup)
            os.replace(staging, K3S)
        finally:
            staging.unlink(missing_ok=True)
            worker.restart()
        def returned():
            try:
                item = node(kube)
                return (item["metadata"]["uid"] == journal["host"]["nodeUid"]
                        and item["status"]["nodeInfo"]["kubeletVersion"] == version)
            except RuntimeError:
                return False
        wait(returned, 420, "K3s did not re-register at the requested version.")
        software.verify(journal["host"]["commit"], kube, timeout=480)


def packages(current, kube):
    status = host_updates.packages()
    count = status["pendingCount"] - status["blockedCount"]
    restart = host_updates.REBOOT_REQUIRED.exists()
    return dict(before=f"{count} eligible, {status['blockedCount']} protected or held", after="Ubuntu updates",
                state="ready" if count or restart else "current", reboot=bool(count or restart),
                evidence={k: v for k, v in status.items() if k != "checkedAt"},
                detail="Refresh indexes and install eligible packages under Ubuntu policy; reboot if requested. "
                "Check for updates below to refresh this estimate.")


def ubuntu(current, kube):
    version = host_updates.os_release()["VERSION_ID"]
    if version == "26.04":
        return dict(before=version, after=version, state="current", detail="Already on the target Ubuntu LTS.")
    ready = version == "24.04" and Path("/usr/bin/do-release-upgrade").is_file()
    return dict(before=version, after="26.04 LTS", state="ready" if ready else "blocked", reboot=True,
                detail="Separate console upgrade. Finish updates, verify a full external backup and keep console access. "
                "After preparing here run sudo magicstick-upgrade-ubuntu at the console." if ready else
                "Requires Ubuntu 24.04 LTS and the Ubuntu release upgrader.")


def hardware(current, kube):
    import apt
    import apt_pkg
    from host_worker import display_gpus
    from host_plan import build_plan
    gpus = display_gpus()
    report = json.loads(output("/usr/local/sbin/magicstick-gpu-preflight", "--json", timeout=90))
    catalog = software.read_json(software.BASE / "profiles.json")
    profile = build_plan(report, gpus, {}, catalog, platform.machine())
    kernel = platform.release()
    plan = dict(before=kernel, after=kernel, state="current", detail="No eligible host kernel or driver changes.")
    if profile["state"] in ("blocked", "available") or not kernel.endswith("-generic"):
        return {**plan, "state": "guided", "detail": "Use System / Hardware and review the GPU profile separately. "
                "Unsupported kernels and experimental driver preparation cannot run here."}
    version = host_updates.os_release()
    if version["ID"] != "ubuntu" or version["VERSION_ID"] not in ("24.04", "26.04"):
        raise ValueError("Unsupported Ubuntu version.")
    cache = apt.Cache()
    names = [p.name for p in cache if p.is_installed and re.fullmatch(
        r"linux-(?:generic|image-generic|headers-generic)(?:-hwe-[0-9.]+)?|nvidia-driver-\d+(?:-server)?(?:-open)?", p.name)]
    drivers = [n for n in names if n.startswith("nvidia-")]
    nvidia = any(gpu.startswith("10de:") for gpu in gpus)
    if nvidia != bool(drivers) or len(drivers) > 1:
        return {**plan, "state": "guided", "detail": "Review NVIDIA ownership in Hardware first; no driver branch switch."}
    if nvidia:
        output("nvidia-smi", "-L")
    for name in names:
        pkg = cache[name]
        if pkg.is_upgradable:
            pkg.mark_install(auto_fix=False, auto_inst=True, from_user=False)
    if cache.broken_count:
        raise ValueError("Unresolved package dependencies.")
    changes = {}
    target = kernel
    for pkg in cache.get_changes():
        candidate = pkg.candidate
        if (pkg.marked_delete or pkg.marked_downgrade or pkg._pkg.selected_state == apt_pkg.SELSTATE_HOLD
                or not candidate or not any(o.trusted and host_updates.eligible_origin(o, version["VERSION_CODENAME"])
                                            for o in candidate.origins)
                or pkg.name.startswith("nvidia-driver-") and pkg.name not in drivers):
            raise ValueError("Unreviewed driver change, removal or held package.")
        changes[pkg.name] = candidate.version
        match = re.fullmatch(r"linux-image-(\d+\.\d+\.\d+-\d+-generic)", pkg.name)
        if match:
            target = match.group(1)
    if not changes:
        return plan
    if target != kernel and (apt_pkg.version_compare(target, kernel) <= 0 or shutil.disk_usage("/boot").free < 400 * 1024**2
                             or not Path("/boot/vmlinuz-" + kernel).is_file()
                             or not Path("/boot/initrd.img-" + kernel).is_file()):
        raise ValueError("Keep the previous kernel and initramfs available.")
    return {**plan, "state": "ready", "after": target, "reboot": True,
            "evidence": {"changes": changes, "gpus": gpus, "nvidia": nvidia},
            "detail": f"{len(changes)} signed Ubuntu packages. Retain the current driver series and previous kernel. "
                      "Keep console access for boot recovery."}


def apply(key, journal, backup):
    if key == "k3s-v1":
        upgrade_k3s(journal, backup)
        return False
    if key not in ("packages-v1", "hardware-v1", "ubuntu-lts-v1"):
        raise ValueError("Unknown host migration.")
    software.atomic(backup / "packages.txt", output("dpkg-query", "-W"))
    shutil.copytree("/etc/apt", backup / "apt", symlinks=True)
    if key == "ubuntu-lts-v1":
        return False  # the separate console workflow owns the release upgrader
    if key == "packages-v1":
        host_updates.execute("all", request_id=journal["requestId"])
        if host_updates.status().get("phase") != "Succeeded":
            raise RuntimeError("Ubuntu maintenance failed.")
        return host_updates.REBOOT_REQUIRED.exists()
    reviewed = journal["target"]
    if hardware(None, None).get("evidence") != reviewed["evidence"]:
        raise RuntimeError("Host driver candidates changed.")
    changes = reviewed["evidence"]["changes"]
    output("/usr/bin/apt-get", "--no-remove", "--no-install-recommends", "-y", "install",
           *(f"{name}={value}" for name, value in sorted(changes.items())), timeout=2700)
    target = reviewed["after"]
    if not all(Path("/boot", prefix + target).is_file() for prefix in ("vmlinuz-", "initrd.img-")):
        raise RuntimeError("Boot files missing.")
    return True


def verify(key, journal, backup, kube, recovery):
    source, target = journal["target"]["before"], journal["target"]["after"]
    if key == "network-v1":
        if network(software.config(), kube, check_ports=False)["state"] == "current":
            return True
        if recovery and control().verify_gateway(kube, False, journal["target"]["evidence"]):
            return False
    elif key == "k3s-v1":
        version = node(kube)["status"]["nodeInfo"]["kubeletVersion"]
        if output(K3S, "--version").split()[2] == version:
            if version == TARGET:
                return True
            if recovery and version == source:
                return False
    elif key == "ubuntu-lts-v1":
        version = host_updates.os_release()["VERSION_ID"]
        if version == "26.04" and journal["host"]["bootId"] != host_updates.boot_id():
            return True
        if recovery and version == source and not output("dpkg", "--audit"):
            return False
    elif key == "hardware-v1":
        if platform.release() == target and journal["host"]["bootId"] != host_updates.boot_id():
            evidence = journal["target"]["evidence"]
            from host_worker import display_gpus
            if display_gpus() != evidence["gpus"]:
                raise RuntimeError("Driver inventory changed.")
            if evidence["nvidia"]:
                output("nvidia-smi", "-L")
            if "1002:1586" in evidence["gpus"]:
                report = json.loads(output("/usr/local/sbin/magicstick-gpu-preflight", "--json", timeout=90))
                if ((report.get("nodeAnnotation") or {}).get("hostDriverReady") is not True
                        or report.get("kernel", {}).get("strixHaloFixes") != "present"):
                    raise RuntimeError("AMD driver did not return to a supported state.")
            if all(output("dpkg-query", "-W", "-f=${Version}", n) == v
                   for n, v in evidence["changes"].items()):
                return True
        if recovery and platform.release() == source and not output("dpkg", "--audit"):
            return False
    elif key == "packages-v1" and not output("dpkg", "--audit") and not host_updates.REBOOT_REQUIRED.exists():
        status = host_updates.status()
        if status.get("requestId") == journal["requestId"] and status.get("phase") == "Succeeded":
            return True
        if recovery:
            return False
    raise RuntimeError("Host maintenance needs review at the local console.")


def console():
    import fcntl
    import time
    import regression_guard as guard
    from upgrade_manager import JOURNAL, identity, models
    if os.geteuid() or not sys.stdin.isatty() or not sys.stdout.isatty():
        raise SystemExit("Use the local administrator console.")
    root = software.STATE
    with (root / "maintenance.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        active = software.read_json(root / JOURNAL)
        if (active.get("step") != "ubuntu-lts-v1" or active.get("phase") != "console"
                or identity(guard.kube, software.config()) != active["host"]
                or not 0 <= time.time() - active["scheduled"] <= 1800
                or host_updates.os_release()["VERSION_ID"] != "24.04"
                or host_updates.REBOOT_REQUIRED.exists() or output("dpkg", "--audit")
                or shutil.disk_usage("/").free < 10 * GIB):
            raise SystemExit("Check pending updates, backup, free space and the current approval in System / Updates.")
        available = output("/usr/bin/do-release-upgrade", "-c", timeout=120)
        if not re.search(r"New release '26\.04(?:\.\d+)? LTS' available", available):
            raise SystemExit("No stable Ubuntu 26.04 LTS release offered. Cancel via Verify recovery.")
        print("Have a verified off-device full backup and recovery media before proceeding.")
        if input("Type UPGRADE 26.04 to continue: ") != "UPGRADE 26.04":
            raise SystemExit("Cancelled. Select Verify recovery in System / Updates.")
        guard.assert_idle()
        if active.get("leaseUid"):
            lease = guard.Reservation(duration=10800)
            lease.uid, lease.owner = active["leaseUid"], active["leaseOwner"]
            lease.renew()
        if any(m["enabled"] for m in models(guard.kube).values()):
            raise SystemExit("Models must remain stopped.")
        active["phase"] = "console-started"
        software.write_json(root / JOURNAL, active)
        print("Review Ubuntu's summary. After the upgrade and reboot check the installed channel and select Verify recovery.")
        subprocess.run(["/usr/bin/do-release-upgrade"], check=True, env={**software.ENV, "HOME": "/root",
                                                                       "TERM": os.environ.get("TERM", "linux")})


if __name__ == "__main__":
    console()
