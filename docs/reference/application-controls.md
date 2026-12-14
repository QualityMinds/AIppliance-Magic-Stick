# Application configuration

## Services, Modules, And Instances

The **Services** screen replaces the former separate Modules and Instances
screens. It is catalog-driven and uses
`ConfigMap/magicstick-module-catalog.data["modules.json"]` for display names,
groups, activation mode, aliases, ordering, dependencies, and optional advanced
parameters.

Application services such as OpenClaw, Hermes, and Paperclip are displayed as
parent cards. Their existing `AppInstance` resources are nested directly below
the matching application, so status, URLs, credentials, and removal controls
remain together. Nested instances are collapsed by default and each application
has its own **Show**/**Hide** control; an expanded application remains expanded
across the periodic dashboard refresh. In the React dashboard, instance URLs
appear only on their instance card; the parent card keeps only the module's own
URLs, including while its instances are collapsed. The **New Instance** action on a parent
card opens that application's configuration directly. The global **Create
Instance** action keeps the two-step type picker for users who have not chosen
an application yet.

Shared AI runtime modules are rendered as compact rows in a separate section.
Technical platform and operator modules stay collapsed by default and can be
expanded explicitly. Filters switch between Applications, AI Runtime, and
Platform without changing any backend resource or lifecycle behavior.

Modules with `activationMode: static` are displayed as status cards but cannot
be enabled or disabled from the dashboard. Modules with
`activationMode: moduleactivation` expose only the currently valid action:
`Enable` for disabled modules and `Disable` for enabled modules. In-progress
modules disable their action button until the request settles.

Catalog entries with a supported `credentials.provider` show a **Credentials**
action only to operators and administrators while the module is enabled. For
LiteLLM, the panel exposes `admin` plus the generated master key used as the UI
password, API authorization value, and local/public API URLs. The API reads
only the fixed `ai/litellm-masterkey-secret`; catalog data cannot redirect it to
another Secret. Credential responses use `Cache-Control: no-store`.

This includes the optional vendor GPU and `kubeai` modules. KubeAI stays
disabled until a local model requests it. Vendor GPU modules are requested when
NFD detects matching hardware; a manually disabled provider is not
automatically re-enabled. CPU models require KubeAI but not the NVIDIA module.
A manual action takes ownership away from automatic lifecycle cleanup.

Progress is phase-based. The dashboard maps existing status phases such as
`Disabled`, `WaitingForModules`, `Starting`, `Reconciling`, `Removing`, `Ready`, and
`Degraded` to visual progress states. These percentages are orientation hints,
not scheduler- or operator-reported completion percentages.
Application Helm installs have a 15-minute deadline to accommodate cold image
pulls. An accepted install is not proof that the application is reachable; check
its current status and endpoint. This install deadline does not change uninstall
or retained-data behavior.
Model Pod creation and runtime startup use indeterminate progress without a
percentage; failures also do not display a completion percentage.
For vLLM-Omni, Kubernetes permission/admission failures appear in the installed
model's status even when no Pod could be created. Temporary API outages remain
Starting and recover automatically; see [Realtime operations](../administration/troubleshooting/realtime.md#qwen3-omni-realtime-operation).

Instances are runtime requests stored as `AppInstance` resources in namespace
`ai-system`. The dashboard shows create controls only for instance types whose
required modules are installed or installable according to the module
catalog and current module status.

**Create Instance** and a service card's **New Instance** use the same dialog.
The card preselects its application. The application list keeps unavailable
types visible and disabled; the Services page identifies their missing modules.
The selected type determines its model, sharing and app-specific fields.
**Configure** starts collapsed, and **Cancel** does not create an instance.

Instance hostnames are derived, not user-entered:

```text
<instance-name>.<instance-type>.<domain>
```

The application catalog may declare a single DNS-label alias in
`route.hostnameLabel`. OpenCode uses `code` and only offers a local
`<name>.code.<local-domain>` address. The same catalog label drives reported
links, gateway hostnames and exact SSO callback registration. Users cannot
override this label through instance values. The local certificate covers
`*.code.<local-domain>` without a wildcard for arbitrary neighbouring services.

For example, an OpenClaw instance named `default` uses:

- `default.openclaw.magicstick.example.com`
- `default.openclaw.magicstick.local`

Every create form shows access mode, minimum role and exposure in the same
place. For applications that support the choice, the default is shared SSO
with local and public hosts; `Public without login` and local-only exposure
remain explicit choices. OpenCode shows fixed SSO and local-only exposure but
offers the same user, group and all-users sharing controls. The minimum role
still applies to every grant, and everyone granted access shares its workspace.
Hostnames remain derived and cannot be entered in the form.

SSO uses host-only token cookies and a callback on the instance's own hostname.
Sibling services do not receive these cookies. Explicitly public instances keep
their UID-bound instance guard; removing a route's policy does not silently make
it public because the shared Gateway denies unprotected routes by default.

After central logout, a top-level browser navigation with a rejected session
restarts sign-in on the same instance host and returns to its root page. It
expires only that host's owned access/ID cookies and uses a short-lived host-only
loop fence. A successful protected response removes the fence, so another logout
can sign in again immediately. Missing roles/grants, changed instance identity
and unavailable verification never become a login redirect. API calls and
mutations remain denied without cookie changes or request replay.

A stopped model with unknown context does not prevent migration of an already
deployed instance's SSO access. The controller verifies the current instance and
its existing UID-bound policies and routes, closes their application backends,
then moves callbacks to the instance hostname. Missing, foreign or changed
ownership blocks migration. No new workload, inference key or application route
is provisioned for an invalid instance. Its model error stays visible and its
backends remain closed until model validation and the normal access guards pass.

The operator, not the instance chart or dashboard, creates `HTTPRoute`,
`SecurityPolicy`, and `ReferenceGrant` resources. Both local and public links
are reported in `AppInstance.status` and displayed on the instance card. The
catalog marks these AI application routes as streaming-capable, so their total
Envoy request timeout is disabled without changing the bounded SSO callback
routes.

Envoy Gateway is also the browser authentication boundary for application
instances. Hermes is configured against the in-cluster LiteLLM endpoint and
its instance URL opens the bundled Hermes dashboard on port `9119`; port `8443`
remains the separate agent gateway used by in-cluster integrations.
Hermes operator 0.2.0 uses the digest-pinned NousResearch `v2026.9.24` image
(agent package 0.21.5). The dashboard itself listens on loopback port `9118`;
the proxy exposes port `9119` only on the Pod IP and validates configured
hostnames and browser origins, including WebSocket upgrades. Native dashboard
session tokens remain required. The removed upstream `HERMES_DASHBOARD_INSECURE`
bypass is not used. Both the operator and proxy retain the common SSO route.
Paperclip runs in private `local_trusted` mode behind an in-pod loopback proxy,
and Odysseus disables its application-local login, so neither presents a second
login after the shared SSO check. Their Services remain ClusterIP-only and are
reached externally only through the operator-generated authenticated routes.
Paperclip's catalogue sets `route.forwardAccessToken: false`: the Gateway still
authenticates the browser and checks roles and the exact instance UID, using the
host-only identity cookie, but does not forward that browser token as a Paperclip
agent credential. Native agent Authorization remains intact. This is not a
blanket header-removal rule, an anonymous external API or an instance-form option;
other applications retain their existing forwarding behavior.
An application may load many script and API resources at once. Those overlapping
requests share only the running pre-OIDC host-readiness check; all resources still
require their normal authentication and instance access checks. No completed
readiness decision is cached, and application code/images do not need changing
for this gateway behavior. A page shell or a Ready Pod alone is not proof that
every resource loaded or its buttons work; installed acceptance checks the
complete page.
Paperclip uses application 2026.1001.0 and upstream operator 0.19.1, with native
loopback overrides and digest-pinned application and OpenCode sandbox images.
Its readiness helper upgrades the pinned Kubernetes plugin on existing volumes.
Guarded plugin/adapter compatibility patches keep workspace synchronization and
execution aligned; see the [execution guide](paperclip-agents.md).

The Paperclip form additionally selects the default chat model, enables the
OpenCode sandbox runtime, optionally selects an existing OpenClaw or Hermes
gateway instance, and sets the maximum concurrent sandbox count. Gateway
selectors list existing matching `AppInstance` resources and are required only
when their checkbox is enabled. These values are stored under
`spec.values.agentExecution`; the dashboard does not create Paperclip
companies, employee agents, gateway credentials or runtime gateway bindings.

## Standalone OpenCode pilot

The optional `opencode` module runs the stock OpenCode Web server and an
unprivileged loopback proxy without an application-specific operator. The terminal
runs in a separate, unprivileged ttyd Pod behind the same instance URL. That URL is
`https://<name>.code.<local-domain>/`. Local SSO checks the configured sharing
policy and minimum role. There is no public host or native pairing
route. The selected LiteLLM alias is required; the controller does not use a
catalog default if the alias disappears.

The proxy serves **Open terminal** at `/terminal/` after the same SSO and
instance grant as the editor. It disables OpenCode's native terminal and shell
endpoints. The terminal mounts only the shared working directory during normal
operation, receives no server or LiteLLM credentials, and cannot initiate network
connections. The server waits for the exact configured LiteLLM model and the
separate terminal before becoming Ready; an HTTP response from the web server
alone does not mean model startup is complete.

Workspace tool permissions are separate from instance sharing. The
`tool-permissions` endpoint stores managed read/search and create/edit decisions
on the existing `AppInstance`. A manager must be explicitly delegated as an
individual and retain current workspace access, including the live minimum role.
Administrators can nominate a manager who has group or role-based access without
gaining workspace use or the right to edit rules automatically. Delegated
managers can nominate individually shared users, not enumerate the directory.
Old instances retain their native defaults until the
first managed rules are saved. The chart applies those rules to the agent in the
existing workspace and prevents recorded approvals from bypassing a revocation
or a mandatory one-time prompt. The instance configuration checksum triggers a
server replacement; the workspace claim and terminal are retained. The API
acknowledges saved intent, not completed reconciliation.

The instance's UID determines its 5 GiB default claim. Files and saved sessions
survive Pod replacement or stopping and restarting the instance. **Stop**
removes the workload and closes streams; **Remove** additionally removes the
instance registration and retains its claim. A new instance with the same
name cannot adopt that claim. Git credentials, Git synchronization and
workspace migration are not configured.

Do not roll out this pilot until the exact Linux AMD64 and ARM64 images pass
the isolated Kubernetes checks for embedded UI, model streaming, terminal
WebSockets, NetworkPolicy and workspace persistence. The local workload test
uses a synthetic OpenAI-compatible provider and loopback port forwarding; it
does not replace the appliance test of the real LiteLLM key lifecycle and SSO
grant. See the [instance access contract](instance-access.md).

## Instance inference keys

OpenClaw, Hermes, Paperclip, OpenCode, Pi and Odysseus each use a separate
LiteLLM virtual key. The catalog's `litellmKey` declaration makes the common
controller provision it before starting the Helm release. AnythingLLM uses the
same lifecycle through its ModuleActivation. Keys have LiteLLM's `llm_api` role:
they can use the shared model catalog but cannot administer the proxy. This
provides separate usage accounting and revocation, not per-user model ACLs or
an automatically assigned spending budget.

Each credential stays in `<instance-name>-litellm`, field `LITELLM_API_KEY`, in
the target namespace; AnythingLLM uses `ai/anything-llm-litellm`. Helm values and
status carry only the Secret reference and a non-secret rollout revision. A
Kubernetes owner UID in the Secret and LiteLLM metadata prevents adoption of
another instance's credentials when a name is reused. The admin key remains
available only to management components and the existing administrator panel.

Suspending an AppInstance blocks its keys; resuming unblocks its current key.
Deleting an instance, or disabling/removing AnythingLLM, revokes its keys and
removes its managed Secret before releasing the lifecycle finalizer. LiteLLM
outages leave cleanup pending and report `WaitingForLiteLLMKey`; retries do not
create extra keys after a lost API response. A missing database record is
recreated from the retained Secret; a deleted Secret revokes the lost key before
replacement. Restore LiteLLM's database and the Kubernetes Secrets together.

To request a rotation, change the owner's non-secret revision annotation:

```bash
kubectl annotate appinstance -n ai-system openclaw-example \
  appliance.magicstick.dev/litellm-key-revision=rotation-2026-10-04 --overwrite
```

Use `moduleactivation` and its name instead for AnythingLLM. The controller
registers the new key before publishing it, rolls the consuming workload and
keeps the previous key valid for 15 minutes. It then revokes the previous key;
long-running workers holding that key must restart within this window. A second
rotation request waits until the previous grace period ends. LiteLLM must allow
custom API keys (its default), so retries can reuse the durably saved candidate.
Provisioning fails without distributing the admin key if this policy is disabled.

AnythingLLM's startup migration removes saved `LITE_LLM_API_KEY` values from
`anythingllm.env`; its managed Secret supplies the current key on every restart.
Other saved preferences and credentials are retained.

## OpenClaw and OpenCode model choices

Both instance forms persist the selected model in `AppInstance.spec.values.model`.
OpenClaw receives a per-instance catalog configuration with that primary model
and its compaction budget. Standalone OpenCode exposes only the selected chat
alias through its instance-bound LiteLLM key. A global default never replaces an
explicit selection. If the chosen model is removed, select a replacement; the
integration does not silently reroute it. See the [model catalog](model-catalog.md#consumers).

OpenClaw uses operator chart 0.40.0 and app 2026.9.8. The app image is pinned by
multi-platform digest independently of the operator's default image tag.
On its own persistent volume, a short-lived init container checks the data
volume root before the gateway starts. It corrects only a root-owned volume root
to UID/GID 1000, leaves an already correctly owned root unchanged, and refuses
unexpected ownership or a changed directory. It never changes files below the
root. This is needed because `fsGroup` alone does not transfer ownership and
OpenClaw needs to tighten the state directory's permissions. The init container
runs as root with only `CHOWN`; the OpenClaw service itself remains non-root.
Clusters enforcing the restricted Pod Security Standard may reject this init
container, in which case installation remains blocked and requires an approved
storage ownership solution. No user data is erased or automatically migrated.
## AnythingLLM settings

The AnythingLLM module uses the digest-pinned 1.17.0 image. A new installation
receives a chat model and context budget from the shared catalog, plus the default
embedding model when one exists. Its native `.env` settings file is mounted from
the same PVC as its documents and database. Preferences changed in AnythingLLM
survive Pod recreation and catalog updates; existing nonempty preferences are
never replaced by the bootstrap. LiteLLM/Qdrant endpoints and their Secret-backed
credentials continue to follow the deployment.

With a genuinely empty initial chat catalog, installation leaves the model and
context preferences unset so the native setup UI is reachable without downloading
a model. An explicitly selected unavailable model or an inconsistent named
catalog default still blocks initialization. Reaching setup is installation/access
evidence only, not a successful model or document-inference test.

Before upgrading an older installation, follow the
[settings migration](../administration/updates-rollback.md#anythingllm-persistent-settings-migration)
to preserve the old container's global preferences. Back up the complete storage
volume before the version upgrade, which runs upstream database migrations.

## Pi Coding instances

The `pi-coding` application runs the upstream [Pi v1.0.0 release](https://github.com/earendil-works/pi/releases/tag/v1.0.0)
through ttyd 1.7.7 on service port `7681`. It uses the standard application catalog,
`AppInstance`, HelmRelease, SSO and instance-sharing flow. The module is optional
and disabled by default; its dependencies are `basis`, `litellm` and `model-catalog`.
Pi instances require namespace `ai`, where the model catalog and LiteLLM Secret live.

The form persists `spec.values.model` and `spec.values.storage.size`. Hostnames use
`<name>.pi-coding.<domain>`. The operator creates the local/public Gateway routes
with unbounded application request duration for the terminal WebSocket; the chart
exposes only a ClusterIP Service. The terminal checks WebSocket origins, accepts
one client at a time, and supplies no URL-controlled command arguments.

The Node 24 Bookworm base image is pinned by OCI digest. An init container downloads
the official Linux amd64/arm64 Pi and ttyd release assets and verifies their locked
SHA-256 checksums before extraction or execution. Pod recreation repeats this
bootstrap and requires GitHub access; Pi's automatic startup network operations are
disabled with `--offline`, which does not disable inference through LiteLLM.
Pins and upstream sources are recorded in
`magic-cluster/apps/instances/pi-coding/files/runtime-lock.json`.

The installer and model preparation use explicit CLI entry points, so Kubernetes'
timestamped ConfigMap symlinks cannot silently skip startup. Installation succeeds
only after both pinned executables pass their version checks in the selected
container. Missing files, failed downloads, checksum errors or incompatible
executables keep initialization failed; the terminal also refuses an incomplete
runtime. No extra privileges or writable root filesystem are required.

Pi starts with the explicitly selected LiteLLM chat model. It reads the shared
`pi-models.json` export through its persistent agent directory; credentials are
environment references, backed by its own `<instance-name>-litellm` Secret, and are never copied
into the model ConfigMap. A missing selected model fails startup instead of choosing
another provider. Catalog changes follow the existing consumer-restart path, and
Pi `/model` reloads the mounted provider file. Per-model compaction budgets leave
space for agent instructions and tool results; other preferences and sessions are retained.

Known image-input and reasoning support is forwarded in the native Pi model
format. When the selected model declares `tools: false`, the browser session
starts with Pi's native `--no-tools`. Pi 1.0 has no per-model tool capability field;
switching models inside a session does not change that launch flag. Recreate the
session after changing the instance selection to change its tool mode.

The process runs as UID/GID 1000 with a read-only root filesystem, dropped Linux
capabilities, and no service-account token or host mounts. Its home directory,
workspace and sessions live on the instance PVC. Removing the HelmRelease retains
that PVC through `helm.sh/resource-policy: keep`; deleting retained data is a separate
administrator operation. Recreating the same instance name reuses the volume.
Readiness confirms validated model configuration and an available terminal, not a
successful inference response. Verify inference with a small request after installation.

## Pipecat

Use [local voice assistants](../user-guide/dashboard.md#local-voice-assistants) to select one verified LiteLLM alias for multiple operations, distinct models or direct speech services, import a flow, and configure access. The browser and `/voice` WebSocket share one SSO route.
Administrators with instance access can [edit the active conversation](../user-guide/dashboard.md#change-a-conversation), its restricted Python handlers and initial variables. Checking a draft never executes it. Saving updates the instance settings and replaces the voice Pod.
