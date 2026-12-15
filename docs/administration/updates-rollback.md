# Updates and rollback

## Release channels

Normal new installations resolve a verified stable product release once and stay
fixed to its Git tag and approved commit. `main` is the integration/development
trunk, not the stable version. Existing main/custom-branch/commit installations
keep their current selection until an administrator explicitly changes it.

Host convergence and Flux use the same approved commit; Flux never independently
follows a semver range or a moving latest tag. A new GitHub release is discoverable
but does not update existing version-pinned devices automatically. No stable
release, an offline catalog or an incompatible old release produces a clear
unavailable state, never a fallback to main or a prerelease. See the
[release process](../development/releases.md).

## Choose a software channel

On a standard managed host (`readonly-public`), open **System → Settings →
Updates → Magic Stick software** as an administrator.

| Selection | Behavior |
|---|---|
| Released version | Choose an immutable published product version; fixed Ansible/Flux commit |
| Development · main | Explicitly follows future integration commits, including host automation |
| Other branch (advanced) | Explicitly follows a trusted existing feature/custom branch |
| Other tag (advanced) | Exact reviewed tag; semantic product tags still require release verification |
| Exact commit (advanced) | Fixed full 40-character commit ID, including local recovery choices |

1. Choose **Released version**, then a version. Prereleases are hidden unless
   **Show prereleases** is enabled. Legacy releases without verified manifests
   remain visible but disabled; installer/mesh component downloads are not product
   versions. **Refresh versions** only reads metadata and preserves your draft.
2. Select **Check channel**. The host resolves the exact tag/commit and verifies
   the immutable release manifest, original license record, coordinated dashboard
   images, operator and runner pins. Critical images must be publicly available
   for the host architecture. Runtime/source mismatches are rejected; unchanged
   compatible images may be reused. This is not a model/GPU/upgrade acceptance test.
3. Review the resolved revision, release notes and per-version BUSL-1.1 publication/
   MIT Change Date. Third parties retain their licenses; installing software does
   not grant a commercial entitlement. Discovery/update requires no entitlement.
4. Select **Apply channel** and confirm the computer name. Existing identity,
   current-preview, idle/maintenance and recovery checks remain mandatory.
5. Verify host/cluster revisions and **Running software details** after success.
   The dashboard may reconnect while services restart.

A preview expires after 15 minutes. A moved tag, changed release proof or branch
advance invalidates it. Version-aware hosts additionally retain the approved
commit/tag identity permanently, so ordinary later convergence cannot silently
follow a moved product tag. Old host workers can retain their settings and use
compatible advanced refs but cannot pretend to support verified version selection.
Historical releases without the management contract need local recovery instead
of a dashboard downgrade. External GitOps remains owned by its deployment repo.

The root-owned `/etc/default/ai-appliance-repo` is the single durable desired
configuration. Version selection saves `MAGICSTICK_PUBLIC_REF`, `_REF_KIND`,
`_REF_COMMIT` and `_TAG_OBJECT`; domain, storage and other installation settings
are preserved. No second selection is stored in a dashboard ConfigMap. The host
runs Ansible and gives Flux the same commit after all checks. The existing
15-minute convergence timer does not authorize an update over active workloads.
Software rollback cannot undo database migrations or Ubuntu upgrades.

The managed public source explicitly clears obsolete branch/tag selectors when
applying its approved commit. An older bootstrap's branch must not constrain a
new commit from another reviewed source. This normal, repeated apply preserves
the source object's identity; it does not delete the source or change a fixed
selection into a moving branch.

For a commit-pinned public source, Flux checks Git every hour as a fallback.
Ansible asks Flux to reconcile a new commit during the normal host update
without waiting for that hour. If Flux already reports a current, ready artifact
for the same commit, Ansible reuses it and only reconciles the Kubernetes
configuration. The host's 15-minute check and the Kubernetes reconciliation
intervals stay the same. External GitOps deployments keep their own timing.

## Upgrade plan

The v1.1.1 upgrade manager separates installing the new software from
authorizing changes to persistent state. On an older release, **before**
switching, [retire KubeOpenCode](#retire-kubeopencode-before-upgrading) and
[save old AnythingLLM settings](#anythingllm-persistent-settings-migration)
if present. Take a verified, external [backup](backup-recovery.md). Keep
local console access and schedule downtime. No new UI can retroactively
intercept a change already applied by an older worker.

1. Use the normal verified channel switch above. Wait for the host, Flux
   and dashboard to agree. Reconnect and use **Check channel** on the
   *installed* selection, even if **Apply channel** is disabled. Branch users
   must review a new head separately. Checking does not install anything.
2. Read **Upgrade plan**. Each versioned entry checks live state, not the
   previous release number. Thus a skipped release does not skip an outstanding
   check. A current entry needs no action. Resolve blocked conditions and check
   again; manual review is not success. Do not start workloads during maintenance.
3. Use **Review** for one available step. Confirm the exact computer name.
   The host rechecks the plan and records the local models that were running,
   stops them and waits for acknowledgement. It restarts only unchanged models
   after verification. Do not change their configuration meanwhile. Each
   interruption needs its own approval. Refresh the check after every step.

| Area | Scope and verification |
|---|---|
| Ubuntu packages | Refresh the estimate under Ubuntu packages below. The step uses the existing all-eligible Ubuntu policy, retains hardware exclusions and holds, saves inventory and APT settings and schedules one reboot only if requested. It does not replace the scheduled policy. |
| Kernel and drivers | Reviewed generic Ubuntu stack, same existing NVIDIA series. Keep the previous boot entry. Unsupported or experimental hardware stays in [Hardware](gpu-setup.md). A driver check is not an inference test. |
| K3s | Single-node SQLite only. The installer target is v1.36.4+k3s1. Check asset hashes, stop the server, save the binary, database and token together and verify each intermediate minor version. A custom datastore or unsupported version needs independent review. |
| Network | Move a qualified stock host to link-independent routing. Verify the dashboard and SSO by its local name on each available link before confirming. Otherwise select **Restore previous network**. Check again: for unconfigured Ethernet ports, review the suggested DHCP route metric in **System → Settings → Network**. Test each port and confirm within three minutes or it reverts. Existing custom profiles are not overwritten. |
| LiteLLM | Drain clients and keep them paused. For an initialized 1.101.0 database, protect the old gateway, park it, check the fence, take a local dump, restore and rehearse in isolation, then run one approved 2 GiB migration Job. Check schema, ledger and gateway before resuming normal use. Chat and streaming require a previously running local KubeAI chat model. Verify client keys and Mesh separately. |
| Ubuntu LTS | Never implicit. Finish other updates, check free space, confirm a full external backup and recovery media. Only on Ubuntu 24.04, separately prepare the change, then run `sudo magicstick-upgrade-ubuntu` at the console within 30 minutes. Review the stable 26.04 LTS offer and Ubuntu prompts. After reboot, or to cancel before starting, check the installed channel and verify recovery. |

### Recovery and later appliance acceptance

If interrupted, automatic host maintenance pauses. Use **Check channel** on
the installed selection even offline. **Verify recovery** checks the recorded
state without retrying a migration. Check the local service journal if blocked.
Never delete the journal or clear a reservation by hand. If the network is
unreachable use the [local maintenance path](network.md). For a bad kernel,
boot the retained kernel from the console. For K3s restore the matching
binary, database directory and token with the service stopped and the original
permissions; follow [K3s backup and restore](https://docs.k3s.io/datastore/backup-restore).
Do not roll back a database by changing the software channel. Follow the
[protected LiteLLM restore procedure](../development/model-integration.md#litellm-gateway-upgrades)
for a failed or uncertain Job; reconcile newer writes first. Retain the matched
backup until recovery is proven. Host-local evidence and archives are private
under `/var/lib/magicstick/host-management/upgrade-recovery/<request-id>/`.
These are not a full OS backup. Keep a separate copy off the appliance.

For a disposable pilot, record the starting release, model identities and
stopped state, database and storage inventory, network paths and login. Test
a direct old-to-new switch, repeat check with no changes, one real reboot,
both network paths and the negative restore path on a separate copy. Verify
Flux, storage, account access, inference, protected gateway and client keys
after each change. Confirm the previously stopped models remain stopped.
Neither CI fixtures nor a successful software switch qualify this live path.

## Three separate update paths

| Layer | Managed through | Important boundary |
|---|---|---|
| Ubuntu packages | [System → Settings → Updates](ubuntu-updates.md) | Current Ubuntu release only; hardware packages have separate exclusions |
| Host configuration | The installed Ansible convergence service | Does not perform an Ubuntu release upgrade |
| Cluster configuration and images | The configured Flux source and reviewed image pins | Building or pushing an image alone does not change a pinned Deployment |

## Before an update

Record the current source revision, image digests, OS/kernel, K3s version and
installed model/application state. Make a [recoverable backup](backup-recovery.md),
review release notes and arrange a maintenance window. Do not assume every GPU
combination was tested because generic CI passed.

## Apply and verify

Use the installation's chosen source/ref rather than editing a temporary checked-out
file. On a managed host, `sudo /usr/local/sbin/ai-appliance-converge` invokes the
installed host workflow. Flux reconciles the commit selected by that workflow.
Follow [platform checks](troubleshooting/platform.md) and
[image promotion](../development/image-promotion.md) for diagnosis and release work.

Verify local login/recovery, routes, storage, GPU registration and one inference
request for every engine you depend on. A disconnected server can reconcile when
it returns only if its configured source includes the change; no offline rollout
is claimed until live state is checked.

## Retire KubeOpenCode before upgrading

Standalone [OpenCode](../user-guide/applications.md#opencode-pilot) replaces
KubeOpenCode, but it does not migrate its jobs, configuration, workspaces or
sessions. Before changing to a revision that removes the old integration:

1. Stay on the current revision. Export anything you need from the legacy
   console and take a recoverable backup of its workspace data.
2. In **Services**, remove each old KubeOpenCode instance through its normal
   removal action. Stopping an instance is not enough. Wait until its release,
   routes and instance keys have been removed.
3. Disable KubeOpenCode and wait for its Flux resources and operator release
   to be removed. Remove any saved KubeOpenCode instance or enabled module
   declarations in separately managed GitOps sources before upgrading.
4. Retry the normal managed software update. Its preflight checks that the
   old service is gone; it never deletes a workload, PVC or CRD.

New OpenCode workspaces use the `<name>.code.<local-domain>` address, selected-user
SSO access and a new volume. Old `.oc` URLs are not redirected, and reusing a name
does not attach old storage. Keep the backup until you no longer need it.

## AnythingLLM persistent settings migration

The update to AnythingLLM 1.17.0 persists its native `/app/server/.env` file as
`anythingllm.env` on the existing storage PVC. Older Magic Stick deployments only
persisted `/app/server/storage`; global preferences changed in AnythingLLM were
still in the old container's filesystem. Before replacing that Pod, save those
preferences inside its storage volume:

```sh
kubectl -n ai exec deployment/anything-llm -- node -e '
const fs = require("node:fs");
const path = require("node:path");
const target = path.join(process.env.STORAGE_DIR, "anythingllm.env");
fs.copyFileSync("/app/server/.env", target, fs.constants.COPYFILE_EXCL);
fs.chmodSync(target, 0o600);
console.log("AnythingLLM settings saved on persistent storage");
'
```

The command copies directly within the Pod and does not display settings or
credentials. `COPYFILE_EXCL` refuses to overwrite an existing migration file;
if it already exists, preserve and review that file before proceeding. Back up
the whole volume, including the database, documents and this settings file,
using the [backup procedure](backup-recovery.md).

Apply the reviewed update through the normal source/channel path. Initialization
fills only missing preferences from the model catalog and mounts the saved file
for the native application. Check the selected chat model, context limit and
embedding model after startup, then test a chat and document search. Keep the
embedding model used for existing indexes unless intentionally reindexing them.

If the old Pod has already been replaced without this copy, the update cannot
recover its ephemeral global preferences. Restore them from a backup or re-enter
them in AnythingLLM. Persistent documents and workspace data remain on the PVC.
The new image runs upstream database migrations; an image downgrade alone is
not a database rollback. Restore a consistent pre-upgrade backup when needed.

## Rollback

Select a previously reviewed source revision/image set in the authoritative
configuration. Assess CRD, database and application data migrations first: rolling
back container images is not guaranteed to roll back data safely. Restore a
consistent backup when required, and test recovery in isolation before production.
Never recreate first-run setup as a rollback shortcut.

Before applying a channel, the worker saves the previous commit, metadata and
local recovery implementation. After an interrupted or failed apply, automatic
host convergence is paused. Review the reported failure, then check and apply a
corrected channel. **Select previous revision** prepares a commit draft for a
compatible prior version; it does not bypass checks or apply immediately.

If the dashboard is unavailable, use SSH or the local console:

```sh
sudo journalctl -u magicstick-software-channel.service --no-pager -n 100
sudo /usr/local/sbin/magicstick-software-recover
```

Recovery runs the saved host runner, restores the previous commit and leaves it
**commit-pinned**. Select a branch again after verifying the appliance. It does
not restore databases, models, application data, OS packages, firmware or K3s.
The recovery snapshot survives an apply retry and is replaced by the next new
successful-switch attempt. Do not delete maintenance state to force a retry.
