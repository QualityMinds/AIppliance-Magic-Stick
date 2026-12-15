# magic-host

Reusable Ansible host automation for the AI Appliance.

The host-management role installs the fixed-scope model-cache inventory/cleanup
helper used by **System → System Status → Model cache**. No cache is deleted automatically.
See [model cache management](../docs/model-cache.md) for the protected workload
checks and the worker/API/controller upgrade contract.

The `host-updates` role configures Ubuntu unattended security updates with a
03:00–05:00 UTC default window and no automatic reboot. Saved per-host settings
are preserved; administrators manage them under **System → Updates**. See
[Ubuntu updates](../docs/ubuntu-updates.md) for package exclusions, maintenance
locking, optional restarts and recovery.

The host-management role also installs bounded Ethernet/Wi-Fi trial and recovery
services using Ubuntu's existing Netplan backend. See
[network management](../docs/network-management.md); installation enables the
helpers but does not apply a different network configuration.

The playbook is intentionally generic. By default, deployments use the reusable local inventory in this repository and provide deployment-specific bootstrap values through `/etc/default/ai-appliance-repo`.

See [../docs/architecture.md](../docs/architecture.md) for the bootstrap flow,
[../docs/configuration.md](../docs/configuration.md) for host metadata, and
[../docs/operations.md](../docs/operations.md) for runtime checks.
End-user installation steps are collected in
[../docs/installation/README.md](../docs/installation/README.md).

## GPU compatibility diagnostics

On Ubuntu 24.04/26.04 x86_64 appliances with an NVIDIA PCI display controller, the
`nvidia-display` role installs Ubuntu's recommended host driver and enables its DRM
framebuffer. This keeps the local first-run and dashboard text consoles visible
when the monitor is attached to NVIDIA HDMI/DisplayPort. K3s labels that node
`nvidia.com/gpu.deploy.driver=false`, so the GPU Operator can still provide its
toolkit and device plugin without replacing the display-owning driver. Once the
host-owned driver is usable, the role also starts and enables
`nvidia-persistenced`. Its vendor unit otherwise stops when no other unit needs
it and removes the socket referenced by the GPU Operator's CDI specifications;
new NVIDIA containers then fail before their entrypoint starts. The Magic Stick
systemd drop-in keeps that service active across reboots and restarts it after a
failure. On a first boot without a usable driver, the role enables the service
but defers starting it until the driver becomes available; it does not turn that
condition into an installer failure.

Nouveau can still own the cards during that first boot. A sysfs-only guard is
installed **before** the NVIDIA packages: persistence services started by package
scripts skip cleanly until every NVIDIA display GPU is bound to `nvidia`.
The role explicitly prepares the next-boot Nouveau denylist and refreshes
initramfs; it never unloads the live console's driver. A fresh, unready K3s Node
starts with `nvidia.com/gpu.deploy.operands=false` and an owned startup annotation.
After the planned reboot, `magicstick-nvidia-handoff.timer` checks driver bindings,
NVML health and the real persistence socket, then releases only that owned gate.
The release restores `nvidia.com/gpu.deploy.driver=false` in the same atomic patch:
the Operator removes individual deploy labels while all operands are disabled.
Manual operand disablement and other vendors are not changed. The handoff uses
the existing maintenance lock and waits out an already scheduled shutdown.
Later convergence removes the no-longer-needed bootstrap operand label from the
K3s drop-in. Failed health, missing socket or changed Node metadata keeps the
gate closed; inspect `journalctl -u magicstick-nvidia-handoff` rather than forcing
a label or repeatedly loading a module. Existing hosts are not newly startup-gated.

After a successful first host convergence, Ansible schedules one clean reboot only if
it changed the NVIDIA display setup on an installer-created host. The installer
media contains no NVIDIA reboot logic: an existing stick following `main` gets
this behavior from the fetched playbook. A same-boot marker prevents repeated
scheduling; an interrupted playbook can finish on a later convergence in that
boot. On CPU-only and AMD-only systems, the role installs no NVIDIA packages,
writes no NVIDIA boot configuration, and schedules no NVIDIA reboot. Existing
NVIDIA hosts need a separately approved restart after convergence. On a new host,
the role reads `ubuntu-drivers devices` and `ubuntu-drivers list --recommended
--include-dkms`: Ubuntu chooses the driver series and matching kernel-module
packages, while APT selects current package versions from the configured archives.
There is no fixed driver series or patch version. The display-driver metapackage
also supplies the matching user-space utilities; this is not a desktop-environment
installation. Missing/conflicting recommendations fail before driver installation.
Existing fully installed Ubuntu NVIDIA driver metapackages are retained without
reselection or upgrading. The GPU Operator's separately pinned container driver
is not used on these host-owned nodes. Package selection alone is not proof of
kernel, console or inference compatibility; validate those on the target hardware.
GPU/kernel exclusions in [Ubuntu updates](../docs/administration/ubuntu-updates.md)
remain unchanged.

Live memory counters use a separate `magicstick-memory-sample.timer` (30 seconds).
It publishes Linux `MemAvailable` and per-PCI AMD VRAM/GTT usage, without engine
probes or hardware changes. Samples expire after 90 seconds in the dashboard;
Kubelet working-set estimates are not used for unified-memory free readings.

The `gpu-compatibility` role installs read-only `magicstick-gpu-preflight` and
`magicstick-hip-smoke` helpers. It does not automatically change kernel,
firmware, ROCm, memory mapping limits, or GPU eligibility. A separate explicit
preparation playbook accepts reviewed, exact package versions; it never reboots
the host. A root-owned timer publishes non-secret host evidence on the local K3s
Node from 20 seconds after boot and every minute, without changing eligibility
labels. Failed publication retries after 10 seconds rather than waiting a full
timer period; boot ID, kernel and Node UID checks remain mandatory.
For Strix Halo, matching KFD heap evidence distinguishes firmware-reserved GPU
allocations from dynamic Linux RAM. The reported model capacity never sums
both; missing evidence stays unknown. This does not protect dynamic RAM from
other processes or change firmware settings.
Configurable UMA capacity is excluded from the hardware identity so an approved
carve-out change does not look like a replaced GPU; the host worker verifies the
exact requested memory settings separately after each restart.
See [GPU compatibility](../docs/gpu-compatibility.md) for evidence,
Strix Halo shared-memory accounting, preparation and optional manual engine tests.

## Entry Point

The `host-management` role installs the shared post-install hardware/power worker
after base convergence. It only inspects until an administrator submits a
confirmed request. Hardware preparation reuses `gpu-prepare.yml`; GPU-specific
kernel changes are not embedded in the installation path. New USB installations
use Ubuntu 26.04.1 with its native Generic kernel, independently of GPU preparation. This does
not migrate existing hosts or approve GPU-specific package changes. See
[host management](../docs/host-management.md) for exact profiles, mixed-GPU
experiment mode, state across reboot, power controls and diagnostic commands.
The same worker supports explicitly confirmed Strix Halo firmware-reservation
and dynamic-memory sliders. It verifies real post-boot RAM before applying the
TTM setting through Ansible and never changes memory just from inspection.

End users with an existing dedicated Ubuntu 26.04 or 24.04 system should start with the
repository-level [`install-from-linux.sh`](../install-from-linux.sh). It checks
that the host is new, writes `/etc/default/ai-appliance-repo`, creates the
first-run marker, and then calls the converge runner documented below. It does
not duplicate the Ansible roles.

Fresh installations use the overridable `k3s_version` role default
`v1.36.4+k3s1`, including containerd 2.x and its native NVIDIA runtime drop-in
imports. Existing K3s binaries are left untouched; updating an older cluster
and checking custom containerd templates is a separate migration step before
adopting NVIDIA Operator 26.7.

On **new Ubuntu 26.04 installations**, the same role prepares the reviewed
containerd AppArmor profile **before K3s can start**. Ubuntu's stacked profile
label can otherwise block gosu's own thread signals and leave PostgreSQL stuck
before initialization, followed by Keycloak HTTP 503 and no first-run console.
Only the exact `cri-containerd.apparmor.d//&unconfined` signal peer is added;
AppArmor stays enforcing, upstream filesystem/mount denials and ptrace rules
remain, and no kernel downgrade or global sysctl exception is applied.

`magicstick-k3s-apparmor.service` loads the host-owned profile after
`apparmor.service` on every boot. The K3s drop-in requires that unit and performs
a read-only `apparmor_profile.py --check` before each K3s start. Repeated
convergence does not reload an owned profile already verified in the current
boot. A separate `/run` attestation is recreated only after successful loading
and enforcement checks. An initial
ownership record allows interrupted bootstrap to resume but is **not** a
successful-policy attestation. Unknown K3s versions, changed profile bytes,
disabled AppArmor, missing signal mediation and an unowned existing profile
fail closed. Existing clusters without that ownership record are not adopted
or restarted. Ubuntu 24.04's existing path is unchanged. See
[AppArmor bootstrap and recovery](../docs/administration/host-management.md#container-runtime-apparmor-bootstrap)
for scope, provenance and verification.

Install the versioned collection dependencies when using a minimal
`ansible-core` environment. The Ubuntu `ansible` package already includes the
community collections, but running this command is safe and keeps development
and CI reproducible:

```bash
ansible-galaxy collection install -r magic-host/requirements.yml
```

```bash
ANSIBLE_ROLES_PATH=magic-host/roles \
  ansible-playbook --syntax-check magic-host/playbooks/local.yml
```

`magic-host/playbooks/local.yml` reads `/etc/default/ai-appliance-repo` when
present and maps these values into Ansible variables. The default
`readonly-public` installer writes only the public Flux source and
appliance-wide runtime settings; GitHub/private values are optional and only used
when `FLUX_BOOTSTRAP_MODE=github`.

| Environment value | Ansible variable |
|---|---|
| `FLUX_BOOTSTRAP_MODE` | `flux_bootstrap_mode` |
| `FLUX_PUBLIC_SYNC_PATH` | `flux_public_sync_path` |
| `MAGICSTICK_PUBLIC_REPO` | public template Git URL used by the converge runner |
| `MAGICSTICK_PUBLIC_REF` | selected product tag after one-time stable resolution; explicit advanced branch/commit remains supported |
| `MAGICSTICK_PUBLIC_REF_KIND` | public template ref field, e.g. `tag` |
| `MAGICSTICK_PUBLIC_REF_COMMIT` | durable approved commit for a selected product tag |
| `MAGICSTICK_PUBLIC_TAG_OBJECT` | original tag object; a moved tag is not silently adopted |
| `AI_APPLIANCE_DOMAIN` | public read-only domain setting |
| `AI_APPLIANCE_DASHBOARD_HOST` | dashboard ingress hostname |
| `AI_APPLIANCE_MDNS_DOMAIN` | local mDNS domain, e.g. `magicstick.local` |
| `AI_APPLIANCE_MDNS_NAME` | local mDNS annotation suffix, e.g. `magicstick` |
| `AI_APPLIANCE_DASHBOARD_MDNS_NAME` | legacy dashboard mDNS name |
| `AI_APPLIANCE_ENVOY_CRDS_POLICY` | Envoy Gateway Helm CRD policy; defaults to `CreateReplace` for appliance-owned clusters |

Optional overrides and GitHub bootstrap values:

| Environment value | Ansible variable |
|---|---|
| `MAGICSTICK_PUBLIC_CHECKOUT` | public template checkout path |
| `ANSIBLE_INVENTORY_PATH` | `ansible_inventory_path` |
| `ANSIBLE_PLAYBOOK_PATH` | `ansible_playbook_path` |
| `GIT_HOST` | `git_host` |
| `GIT_OWNER` | `flux_github_owner` |
| `GIT_REPO` | `flux_github_repo` |
| `GIT_BRANCH` | `flux_github_branch` |
| `FLUX_CLUSTER_PATH` | `flux_cluster_path` |
| `AI_APPLIANCE_PRIVATE_CHECKOUT` | external deployment checkout path |
| `FLUX_GITHUB_TOKEN` | `flux_github_token` |

## Converge Runner

The `ansible-pull-timer` role installs `/usr/local/sbin/ai-appliance-converge`. The runner:

- updates the public template checkout from the selected branch, or retains an explicit tag/commit pin
- updates the external deployment checkout in `github` mode
- runs the public playbook with the configured inventory, defaulting to the public local inventory
- uses `FLUX_GITHUB_TOKEN` through a temporary `GIT_ASKPASS` helper when a token is present

In `readonly-public` mode the runner skips the external deployment checkout and
Flux reads only the public Magicstick repository.

When the root service has no home directory in its environment, the converge
runner uses a private directory under `/var/lib/magicstick/host-management`.
This keeps Kubernetes client caches out of the source checkout. Only the known
legacy discovery and HTTP cache directories in the public playbook are ignored;
the network maintenance command still rejects other unreviewed checkout changes.

Administrators can select a verified released version, or explicitly choose a
development `main`/custom branch, tag or full commit
under **System → Settings → Updates**. The existing host-operation worker handles
check/apply, immutable-image preflight and recovery; it does not execute Git from
the API process. The host's resolved commit is passed to Flux so the two cannot
follow different branch tips within a convergence run. The same metadata file is
retained. See [software channels](../docs/administration/updates-rollback.md) for
the workflow, supported installations and local recovery.

The [upgrade plan](../docs/administration/updates-rollback.md#upgrade-plan)
is explicit maintenance on an installed revision, not another converge role.
Do not enroll databases or execute migrations from timers or bootstrap.
Keep the host-only recovery journal and the original component backups
private. Review supported K3s hops together with the installer pin.

K3s configuration has one steady-state writer: the `k3s` role creates the
initial file only when it is missing; after Flux and identity discovery,
`kubernetes-oidc` renders the complete configuration with the effective domain,
current host IP and OIDC trust. Repeated runs with unchanged settings do not
restart K3s. Actual configuration or identity-CA changes still trigger a restart;
the bootstrap stage never temporarily removes the existing IP SAN or OIDC settings.

```bash
/usr/local/sbin/ai-appliance-converge
```

`FLUX_GITHUB_TOKEN` is a secret. Provide it at runtime or through an approved secret management mechanism. Do not commit it.

## First-Run Setup

The `first-run-setup` role distinguishes installer-created machines from
upgrades, initializes `ApplianceSetup/local`, and installs the local console
command:

```bash
sudo magicstick setup show
sudo magicstick setup reissue
```

The installer marker creates `Pending`; an existing host without that marker
is initialized as `CompletedLegacy`. This fail-closed rule prevents a repository
upgrade from exposing the setup route on an already running appliance.

On a new installation, `magicstick-setup-console.service` waits for
`cloud-final.service`, switches the physical display to virtual console 9, and
maintains a concise appliance page without touching the installation log on
virtual console 1. Its centered, color-coded panel shows the configured mDNS
name, one primary private LAN address, the prominent claim, the TLS fingerprint,
and the next steps while filtering loopback, CNI, bridge, and virtual Ethernet
addresses. The page refreshes after claim reissue and completion; `setup show`
remains a non-clearing shell command.

After the first-run claim is completed, the setup cleanup hands virtual console
9 to `magicstick-dashboard-console.service`. The `dashboard-console` role runs
the packaged Node.js client from an isolated CLI runtime Deployment with no
Service or ingress and attaches its interactive TUI to the physical monitor. The
monitor signs in automatically through the generated in-cluster
`magicstick-console-client` Secret, so it works without a network or a second
device; administrators can lower its access level or switch it off, which
falls back to a Keycloak device-flow URL and one-time code. No password is
installed on the host. A user who signs in on the console keeps private token
state in `/var/lib/magicstick/dashboard-console`, mounted only into the console
runtime.
Use `Ctrl+Alt+F1` for the system console and `Ctrl+Alt+F9` for Magic Stick.

A mouse attached to the appliance works on that monitor: the launcher runs the
TUI behind `/usr/local/sbin/magicstick-console-mouse`, which reads
`/dev/input/mice` and feeds mouse reports to the TUI. Without a mouse or with
`dashboard_console_mouse_enabled: false` the TUI starts directly and is operated
with the keyboard.

USB sticks let the monitor save downloads and import files such as a signed
license. Nothing is mounted when a stick is inserted: when a signed-in console
user saves or opens a file, the TUI writes a request into
`/var/lib/magicstick/console-transfer/requests`, and
`magicstick-console-usb.path` runs `/usr/local/sbin/magicstick-console-usb` as
root. It mounts USB sticks formatted as FAT32 or exFAT below
`/var/lib/magicstick/console-transfer/usb` with `nosuid,nodev,noexec` for the
console runtime user only, unmounts one on request, and answers in `status/`.
Disks with mounted system filesystems, active swap or an EFI system partition are
never offered. The console runtime sees these mounts through mount propagation.
`dashboard_console_usb_enabled: false` switches the helper off.

Before the first-run console is shown, the `kubernetes-oidc` role waits for the
Flux-managed identity CA, installs only its public certificate on the host,
restarts K3s with the Keycloak issuer/client/group claim contract, and publishes
non-secret readiness metadata for the dashboard's **Kubernetes Access** tab.
This stage never writes a human token, password, client secret, or private CA
key. The readiness metadata uses the current private host IP for the Kubernetes
API endpoint while retaining the mDNS-based Keycloak issuer. This avoids
OpenLens proxy failures caused by clients that do not use the macOS mDNS
resolver. See [../docs/authentication.md](../docs/authentication.md) for the
access levels and kubeconfig flow.
