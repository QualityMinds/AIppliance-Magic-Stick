# Dashboard API and authorization

The Magic Stick Dashboard is the user interface for the Appliance control plane.
It reads Kubernetes status and writes runtime intent resources. It does not
directly install workloads, create Flux Kustomizations, or manage app resources
itself.

Browser login lifetime is configured in Keycloak, not through this API. Its
optional [Remember me policy](../concepts/identity.md#browser-session-lifetime)
does not change access-token validation, API keys or service-account rights.

The internal session and UID-bound instance guards distinguish rejected
authentication (401), missing access (403) and unavailable verification (503).
Only GET/HEAD top-level HTML navigation with an existing owned host cookie and
no pending reauthentication fence may turn a confirmed 401 into a 303 to `/`.
The response expires only `__Host-MagicStickAccessToken` and
`__Host-MagicStickIDToken` on that same host and sets a 60-second
`__Host-MagicStickReauth` fence. No request-derived redirect destination or
cookie Domain is accepted. The Gateway clears the fence only on a subsequent
successful protected response; redirects and errors cannot reset the bound.
Navigation hints never grant access. API/fetch requests and mutations retain
401 without redirects, cookie changes or replay, and real authorization/UID
denials and verification outages never clear cookies.

The pre-OIDC gRPC callback gate inspects only the request authority. Concurrent
requests for the same canonical host share one **in-progress** complete readiness
check, not a user-authorization result. Its entry is removed before completion is
published; the next non-overlapping request and every distinct host obtain a fresh
check. Both positive and negative completed results are discarded. Existing
route/policy and callback-owner revision checks, the seven-second dependency
deadline, fail-closed 503 behavior and per-request authentication remain intact.
Scripts and other page resources do not receive an authentication exception.
Failure diagnostics contain only fixed reasons, bounded HTTP status codes and
elapsed milliseconds, never headers, response bodies or exception text.

The post-OIDC HTTP session/instance guards use the same API listener as normal
API requests. Its pending accept queue is explicitly bounded to 128 connections
instead of the standard library's five-slot default, so a parallel application
resource burst can wait for dispatch. This is not an authorization cache or a
worker/concurrency guarantee. Every protected resource still performs its live
session and current instance/role/grant checks. HTTP response framing and the
existing connection-close behavior are unchanged. A peer disconnect during a
guard response closes that connection without writing a second response or
replaying a request. Failure records contain only a generated opaque `check_id`,
an allowlisted stage/reason, status and bounded elapsed milliseconds; request
paths, identity values, headers, bodies and exception messages are excluded.
The status is unknown (`null`) after a response-write failure, not an invented
HTTP 503 attributed to the identity provider.
See [identity validation](../development/identity-validation.md#authenticated-application-resource-fanout)
for the distinct transport and browser acceptance gates.

Model create/update payloads accept optional `local.capabilities` or
`external.capabilities` objects containing `tools`, `vision` and `reasoning`
booleans. Omitted fields remain unknown; string/numeric booleans and unsupported
keys are rejected. Model edits retain the existing revision check and preserve
unmodified capability settings; `capabilities: null` on an edit removes the
declaration. Registered models return the effective optional `capabilities`
object. See [Model capabilities](model-catalog.md#model-capabilities).

For the step-by-step end-user workflow after first-run setup, see
[installation/after-installation-dashboard.md](../get-started/first-model.md).

```text
React browser dashboard
  -> Envoy Gateway OIDC login and forwarded access token
Terminal client (CLI or TUI)
  -> Keycloak Device Authorization Flow
  -> Envoy Gateway JWT validation on api.<mDNS-domain>
Attached appliance monitor (TUI)
  -> automatic magicstick-console service-account token, cluster-internal only
Both
  -> Dashboard Backend API
     -> Kubernetes API
        -> ModuleActivation, AppInstance, and ModelActivation CRs
        -> Magic Stick Operator
        -> Flux Kustomizations, HelmReleases, and native KubeAI Model resources
     -> dedicated Keycloak user-administration client
        -> Keycloak Admin REST API
     -> dedicated Keycloak federation-administration client
        -> managed OIDC/SAML providers and fixed role mappers
     -> LiteLLM key-management API
        -> named virtual API keys in LiteLLM PostgreSQL
     -> Keycloak Kubernetes access groups
        -> OIDC-authenticated Kubernetes API and RBAC
```

## Role

The dashboard may:

- read `Appliance/local`
- read `ConfigMap/magicstick-module-catalog`
- read `ConfigMap/magicstick-app-catalog`
- read model presets and the generated `ConfigMap/ai-model-catalog`
- read Flux, Pod, Service, Ingress, ConfigMap, Event, and GPU metric status
- read and patch the runtime settings `ConfigMap/ai-appliance-settings`
- create or patch `ModuleActivation` resources for catalog-driven modules
- create or delete `AppInstance` resources for supported instance types
- create or delete `ModelActivation` resources for local and external models
- create Dashboard-managed provider API key Secrets in namespace `ai`
- read the generated LiteLLM UI password and API master key when an operator or
  administrator explicitly opens the module credential panel
- read OpenClaw instance credentials when the generated instance exposes them
- list and administer human Keycloak users when the signed-in actor has
  `magicstick-admin`
- create, list, and revoke Dashboard-managed named LiteLLM virtual keys when
  the signed-in actor has `magicstick-admin`
- assign SSO-bound Kubernetes access to existing Keycloak users and generate
  token-free OIDC kubeconfigs when the signed-in actor has `magicstick-admin`
- validate, create, update, disable, and delete dashboard-owned upstream OIDC or
  SAML providers and exact claim/attribute-to-role mappings when both a live
  administrator and the `federated-sso` entitlement permit it

The dashboard must not replace the Magic Stick Operator, Flux, OpenClaw, Hermes,
Paperclip, KubeAI, LiteLLM, or direct app instance reconcilers.

## Backend API

### Regression runs

All `/api/regression` routes require a Dashboard administrator; mutations use
the existing same-origin/CSRF protection and verify the live administrator.
They do not require, consult or activate a product license. Missing, expired,
invalid or unavailable license status must not gate the runner lifecycle or
report downloads; this does not bypass entitlement checks in individual tests.
No request accepts a runner image, URL, script, command, manifest or credential.

Before the optional runner has been installed, an empty installation returns
`runtimeAvailable: false` and an unverified `lock.state: blocked`, allowing the
administrator to enable the module. Status polling does not read the test Lease
before its namespace-scoped permissions exist and never claims a free lock.
Retained registration, runtime metadata or previous runs still require the real
lock check; an unexpected permission error remains an error, not an empty lab.

| Route | Contract |
| --- | --- |
| `GET /api/regression` | Registration/runtime readiness, latest 30 runs, progress/results, lock state and external-runner limitations. Read-only. |
| `POST /api/regression/register` | Exact `confirmation: "DISPOSABLE TEST SERVER"`, `acknowledgeDisruption: true`; immutable Appliance/Node-bound test marker, no production fallback. |
| `POST /api/regression/runs` | 32-lowercase-hex `requestId`, `acknowledgeDisruption: true`, optional `phases` array of distinct integers 0–8 (1–9 entries; default all), optional `testMode: non-destructive\|full` (legacy default full), optional advertised `diagnosticSelection` ID (requires full mode and exactly that profile's phase). Idempotent `RegressionRun` intent and generated private test account; no UI Job writes. |
| `POST /api/regression/recover-lock` | 32-lowercase-hex `requestId`, reviewed `expectedLockRevision: "<Lease UID>:<resource version>"`, `acknowledgeCleanup: true`; idempotent recovery-only intent. No test phases or forced Lease deletion. |
| `GET /api/regression/runs/<id>` | Durable run status. |
| `POST /api/regression/runs/<id>/cancel` | `acknowledgeDisruption: true`; cancellation intent, bounded teardown, retained recovery evidence. |
| `GET /api/regression/runs/<id>/archive`, `/html`, `/junit` | Allowlisted completed report attachment, at most 64 MiB; never private input/journal/log download. |
| `GET /api/regression/preflight-logs` | Private runner-only bounded diagnostic read; additional exact active-run/generated-account and workload-identity guards below. Never a report download or general administrator log endpoint. |

The fixed Phase 5 `services` diagnostic is offered only with runner capability
`diagnosticSelectionVersion: "3"`; version 2 retains the existing Phase 2–4
profiles. It requires full mode and phases `[5]`, keeps its selection immutable
and never enables deferred workflows in ordinary runs. Its catalog-derived
installation/access/removal evidence is separate from model integration or
whole-Phase-5 acceptance.

The optional private diagnostic read requires exactly `runUid`, `namespace`,
`deployment`, `container`, `deploymentUid`, `generation` and `podUid`, each once.
Only Dashboard web/API and the Flux kustomize-controller are server-allowlisted;
arbitrary targets, paths or log options are rejected. The registered Appliance
and Node identities, Running full-test intent, installed runner image/source,
run-owned retained Secret and generated user ID must match. A human administrator,
different test identity, cancelled/terminal run or non-destructive/recovery run
cannot use this route. No license is required and no new RBAC is granted.

Both sides of the log read independently verify the exact Deployment UID and
generation and Pod UID through its controlling ReplicaSet. Changed identity
returns 409 with no logs. At most 80 lines / 16 KiB from the last 120 seconds are
read from current and, after a restart, previous container output; each read has
a two-second timeout. Responses are `no-store` and use the private
`RegressionPreflightLogs` contract. The runner additionally bounds requests and
responses, captures only on its first failed baseline, and stores raw text solely
in its private directory. Older/unavailable endpoints yield an explicit diagnostic
gap, not a permission fallback or a different test outcome. Normal status and
report exports never include these raw logs.

Phase selections are sorted and immutable. Repeating a request ID with a
different selection returns 409; empty, duplicate or invalid phases return 400
before account creation. For example, `phases: [3]` starts only Phase 3, with the
same automatic previous-run cleanup and baseline checks. Unselected phases are
not executed or credited as passed. The saved `phases` and selected-phase
progress/results remain available after reload.

Optional `diagnosticSelections` in status lists fixed `{id,title,caseIds,phase}`
profiles from the Git-owned regression catalog. It is empty on unsupported
runner versions. `diagnosticSelection` in a start request and saved run is an
immutable ID, not a command, regular expression or arbitrary case list. Current
profiles include `external-route` in Phase 2, `gpu-validation-single` and
`gpu-validation-all` and `ollama-two-card-copies` (only `MGPU-02 /
p3-replicated-ollama-2`) in Phase 3, and `slot-race`, `reload`, `restoration`,
`remaining`, `slot-consumers`, `ollama-two-card-split` (only `MGPU-01 /
p4-multigpu-ollama-2`) and `ollama-four-card-split` in Phase 4. The Git-owned
catalog may further restrict existing variants; a request cannot supply variants,
grep expressions or commands. Only `testMode: full` with exactly the advertised
phase (`[2]`, `[3]` or `[4]`) is accepted. A changed selection for the same request ID returns
409, and unsupported images or schema pruning stop before account provisioning.
The operator independently checks the pinned runner's versioned capability,
catalog and exact image/source before scheduling. Mixed older operators/images
cannot interpret this intent as a full run. Results and JSON/HTML/text/JUnit
retain the bounded diagnostic scope and never certify full-phase acceptance.

New Phase 5 reports record product-service/application live exclusions in the
existing `excludedSteps`: `phase5/applications-live (deferred to separate regression)`,
`phase5/services-live (deferred to separate regression)` and
`phase5/service-credentials-live (deferred to separate regression)`. Only live
service/app tuples are excluded, not their isolated contracts or core users,
authentication, keys, licenses, Kubernetes, model/GPU checks and exact cleanup.
No synthetic Passed/Blocked results are created for exclusions. Older reports
retain their recorded Hermes-only exclusion and all original failures; missing
historical metadata does not acquire today's exclusions.

`testMode` is also immutable and included in run responses. Reusing a request ID
with a different mode returns 409 before provisioning. Unknown/coerced modes are
rejected. The Dashboard explicitly defaults to `non-destructive`; older requests
without this field retain full semantics. Safe-mode rejection is never retried
without its mode. If an older installed CRD prunes the field, provisioning stops
before creating an account. A distinct credentials-ready annotation and runner
entrypoint prevent older operators/images from falling back to destructive tests.

Non-destructive runs use a generated viewer account, no Kubernetes grant, isolated
ephemeral inputs and the sanitized report PVC only. They run existing isolated
suites plus GET-only selected-phase inventory, not the mutating setup/cleanup,
model inference/lifecycle or maintenance adapters. Active models are allowed.
Previous runs needing cleanup or a held Lease reject the start; neither recovery
accounts nor locks are adopted. These tests still use a registered dedicated lab
and create their own Job, account and reports. `result.testMode` and
`result.excludedSteps` describe intentional exclusions separately from failures
and prerequisites. JSON/HTML/text/JUnit retain the selection; JUnit has a separate
`magicstick-not-selected-by-test-mode` skipped suite. No full-phase acceptance is
credited by a successful limited run.

Run IDs are `regression-<32 hex characters>`. The operator, not the browser/API,
creates Jobs in `magicstick-regression`. Phases are `Queued`, `Preparing`,
`Starting`, `Running`, `Recovering`, `Cancelling`, and terminal `Passed`,
`Failed`, `Blocked`, `Cancelled`. Kubernetes Job completion means execution
finished, not that the suite passed. Blocked rows expose fixed reason/action,
phase/variant/layer and available stage/trace identity. Credentials are deleted
by a restart-safe API cleanup worker only after the exact run-owned Pod has
terminated and setup/recovery completed, using exact user attributes and Secret
UID/resource-version checks. A killed/interrupted setup retains the generated
identity needed by its private restoration receipt. `recoveryAvailable` allows
the next run to reuse that exact original account after Pod termination and
Lease drain, before ordinary tests. It never substitutes the human's account or
clears a lock. Successful recovery cleans the whole credential lineage.

Normal start performs the same old-run cleanup before a fresh test execution;
no successful rows or test progress are resumed. The separate cleanup action
keeps its existing `/recover-lock` route and `operation: recover-lock` contract.

New run/status/result objects optionally include resource `cleanup` with
`state: unknown|required|running|verified|blocked`, `checkedAt` (UTC timestamp),
and allowlisted `reason`/`stage`. This is separate from the top-level cleanup
action's `available`/`revision` fields and from `credentialsCleaned`, which only
describes the generated test account. New mutating runs retain that account until
resource cleanup and setup-access restoration are verified. Missing legacy fields
are not proof of a clean baseline; historical reports and test outcomes stay
unchanged. A report-only export failure does not revoke a verified cleanup receipt.

The existing `result.counts` totals count all case/variant/layer evidence,
including isolated/live checks and runner/cleanup errors without a scenario ID.
`result.blockedCounts` partitions only that evidence. `executionCounts` and
`executionBlockedCounts` count recorded executable scenarios separately;
`evidenceCounts.fixture/live` retain the environment split. These units are not
interchangeable: neither overlapping phase totals nor the bounded public case
list reconstructs the global counts. Dashboard **All checks** and new HTML/text
reports present evidence first, then scenarios; JSON/JUnit keep their meanings.
Missing legacy/final totals mean unavailable, not zero. Progress-only scenario
counts are preliminary; 100% progress is not a pass or a cleanup receipt.

Failed result rows can optionally carry allowlisted `causeReason` / `causeStage`
separately from the outer cleanup error and fixed, sanitized `diagnostics` lines.
These describe observed resource presence, identity/revision matches, deletion,
remaining Pod/catalog counts, timing and available API method/endpoint class/status.
Raw names, resource UIDs, URLs, headers and bodies are not included. Unknown reads
remain unknown. Malformed or unavailable diagnostic captures are explicit; none
of these fields authorizes recovery or proves successful cleanup. Existing
endpoints and permissions are unchanged; older rows without these fields remain
readable and are not retrospectively enriched.

`lock` contains `state: free|active|stale|blocked`, `canRecover`, a fixed public
`message`, and an optional opaque `revision`. Only a terminated, installation-
bound Kubernetes run with a known journal owner can offer recovery; external
journals are unavailable to the Dashboard. Actual journal and resource-UID
verification occurs in the runner, not in status polling. Confirmation binds
the reviewed Lease UID/resource version and original journal run ID; changed
locks are refused before cleanup. Recovery runs expose `operation: recover-lock`
and `phases: []`; ordinary and older runs use `operation: tests`. Recovery uses
the same retained storage, generated-identity restoration and scoped adapters,
does not prepare fixtures or launch tests, and publishes a sanitized report.

`cleanup` separately exposes `available`, `message`, optional `revision` and
`runId`. It can offer cleanup while `lock.state` is `free` when retained setup
access belongs to that exact old journal. The reviewed `lockRecovery` then has
`released: true`; its Lease UID/resource version, original journal, free state,
resource absence and access restoration are all checked again by the runner.
The request route and `expectedLockRevision` field remain compatible. A new or
changed owner is never released, and a host software reservation is not a test
cleanup target.

Outcomes remain `Passed`, `Failed`, or `Blocked`. New reports add optional
`blockedBy` to blocked cases: `kind` is `prerequisite`, `failure`, `cancelled`, or
`unknown`; recorded `caseId`, `reason`, `stage`, `executionId`, and `traceRunId`
identify the blocking check. Only catalogue IDs, known reason/stage values and
validated trace identities are exposed. A dependency inherits its own recorded
scenario cause, never an unrelated failed test.
`result.blockedCounts` counts case/variant/layer evidence by those four kinds;
`result.executionBlockedCounts` and `progress.executionBlockedCounts` count
blocked executable scenarios separately. Phase result rows carry both breakdowns.
A scenario that failed remains one Failed execution even if some of its evidence
rows were blocked. Older responses remain compatible; absent cause evidence is
shown as unavailable/unknown. JUnit keeps blocked rows as `<skipped>` and adds
`blockedKind` and recorded `blockedByCase`, `blockedByReason`, `blockedByStage`,
`blockedByExecution`, and `blockedByRun` properties.
New reports mark a missing required execution/layer record with
`MISSING_EVIDENCE` at `report-evidence` as a harness failure. A recorded cleanup
failure retains its original case, step and trace across child and phase
boundaries. Historical reports are read without synthesizing new outcomes.
An export-only failure retains the completed `result` and phase/scenario counts,
adds a failed `HAR-10` evidence row with `reason: REPORT_EXPORT` and
`stage: report-export`, and leaves `reportAvailable: false`. It does not set
`credentialRecoveryRequired` when setup and workload cleanup were verified clean;
an existing real recovery requirement remains set. Download failure is not a
new failed scenario or a replacement HAR-02 preparation result.

`result.preparation` is optional. When present, it exposes the sanitized
automatic preparation outcome, fixed reason/stage/detail, a public explanation
and next action. `result.evidenceCounts` optionally separates `fixture` and
`live` Passed/Failed/Blocked evidence; it is omitted for older reports without
complete environment labels. A Failed preparation can coexist with Passed
fixture checks and zero Passed live checks. Neither a missing field nor a green
fixture count is evidence of live acceptance. These fields never include raw
worker output or private paths. Failed lock recovery also exposes its bounded
setup diagnostic in the recovery result and status message; it does not release
the Lease or mark a historical run Passed.

`ModuleActivation/regression` installs the optional report service, scoped RBAC
and retained storage; it is disabled by default. Runner image and SHA are
CI-owned, never selected by a dashboard request. Registering a new installation
does not silently adopt an older test marker.

### Local configuration policy

`/api/models` exposes the existing compute-target catalog as
`computeTargets.engineCatalog`. Engines and Realtime profiles can advertise
`configuration: {sources, discovery, memory, task, maxOutputTokens}` for the
shared Create/Edit form. Source choices are `search|preset|direct`; discovery
uses artifacts or whole repositories; memory uses ordinary estimates or staged
planning. This presentation metadata adds no engine or mutation endpoint.
Existing KV choices, target availability, GPU strategies and CPU defaults remain
authoritative. The create/update API still validates the selected runtime intent.

Omni accepts the existing `local.cpuResources` alongside `local.realtime`.
Partial edits preserve omitted fields; `cpuResources: null` removes the override.
The same immutable engine/source/target and expected-revision protections apply.
Ordinary KV, parallelism, vision overrides and MiB budgets remain rejected for
the current Omni adapter. See [model controls](model-controls.md).

### Automatic model task detection

Local creation accepts `local.modelType: "auto"`. The API resolves the task
before saving a `ModelActivation`; its stored value is always `chat` or
`embedding`. A tested preset's task is authoritative. For dynamic models, Hugging
Face pipeline metadata identifies the task, with a generation architecture as
a fallback when no pipeline tag exists. Ollama follows its runtime's complete
GGUF metadata: an architecture-specific `pooling_type` key identifies embedding;
without it the model supports completion. Missing/incomplete metadata stays
unknown. Repository names and GPU selection are not task evidence.

`POST /api/models/estimate-memory` accepts `modelType: "auto"` and returns
`detectedModelType: "chat" | "embedding" | null`. Unknown metadata uses a
conservative Chat estimate but does not choose a task for creation. The caller
must then submit an explicit `chat` or `embedding`; unresolved automatic creation
returns HTTP 400. Explicit types and older callers that omit the field remain
supported. Discovery accepts an empty `modelType` to list both tasks.

### Application model parameters

Catalog-owned module parameters of `type: "model"` declare a `modelType` of
`chat` or `embedding`. A nonempty value must match an available model ID of that
type in the generated catalog, otherwise enabling returns HTTP 409. Empty values
use the application's catalog default. AnythingLLM's `chatModel` and
`embeddingModel` parameters seed missing native preferences; they do not change
global model defaults or overwrite saved application settings and indexes.

### OpenCode tool permissions

`GET /api/instances/<name>/tool-permissions` returns the OpenCode rule state
and the caller's management capabilities. The endpoint accepts ordinary
Magic Stick user sessions that have current access to the workspace. Administrators
can inspect and bootstrap management separately from workspace access.

`PUT` to the same endpoint takes the returned `uid` and `expectedRevision`
(the returned `revision`), plus exactly one of:

- `permissions`: both `inspect` and `edit`, each `allow`, `ask`, or `deny`.
  Only a current workspace manager may change these rules.
- `managers`: a list of explicitly nominated user IDs. An administrator
  or current workspace manager may change it. A new nominee must already
  meet the workspace access policy; only administrators may nominate a
  user whose access comes from a group or the required role rather than
  an individual grant. No workspace access is granted by this endpoint.

A stale revision or replacement instance returns HTTP 409. A successful write
saves runtime intent; it does not promise that the server replacement has
finished. See [application configuration](application-controls.md#standalone-opencode-pilot).

### NVIDIA multi-GPU models

For ordinary NVIDIA vLLM, the FP8 entry under `kvCacheTypes.VLLM` reports
`unavailableReason` for automatic placement and `deviceChecks` keyed by
node name, node UID and GPU UUID for explicit placement. An empty reason is not
a guarantee that an arbitrary model will fit or run. The API checks again on
create, edit and start: an incompatible or unverifiable FP8 request returns
HTTP 409 (`KV_CACHE_INCOMPATIBLE`) before changing a ModelActivation.
Stopping and deleting remain available. Auto does not require the FP8 capability.

For ordinary NVIDIA models, both memory-estimation endpoints return
`physicalMaximumMi` (nullable) separately from unreserved `maximumMi`, with
`memoryBudgetScope: per-device`. Without an explicit DRA card selection,
automatic placement receives one GPU: `maximumMi` is bounded by the smallest
eligible physical card, never aggregate DCGM/pool VRAM. Only schedulable nodes
matching the target/engine selector contribute. Unknown candidate capacity
remains null. Create/update reject a known physically oversized one-card budget
even with `allowMemoryRisk: true`; estimated underbudgeting and unreserved
oversubscription retain their separate documented risk contract. Edit estimates
exclude the old model's own reservation, never add its old budget to physical
capacity. This does not select or promise an exact device-plugin GPU.

The existing local-model create, estimate, edit, start and stop endpoints remain
the only control path. Optional `local.gpuDeployment` selects `single`, `split`
or `replicated`. Omission preserves existing single/split behavior; replication
must be explicit. A local model may supply `gpuDevices` instead of
`gpuDevice`; both contain exact node-UID/GPU-UUID identities from `/api/models`.
The API validates the entire same-node NVIDIA group, its live DRA state,
every slot, per-card physical/unreserved VRAM and the combined host RAM budget. A memory
risk acknowledgement cannot bypass slot admission, hardware identity, physical
VRAM capacity or the group's verifiable host RAM ceiling.

For DRA-bound `computeMemory.devices`, `gpuCapacityMi` and
`gpuCapacitySource: nvidia-dra-inventory` expose physical capacity from the
current NVIDIA DRA inventory. Group exact identities on the same node with known
positive capacities; GPU models and capacities may differ. `productName` is a
display value rather than an equality requirement. An unknown inventory capacity
must not fall back to a telemetry value. `totalMi` retains its live/planning
meaning: DCGM free plus used memory when measured, or inventory capacity when
no sample exists; the latter keeps `freeMi: null` and `metricsAvailable: false`.
Different live totals do not determine group eligibility. The maximum equal
per-card budget is the minimum unreserved capacity across selected cards, also
bounded by every card's physical inventory capacity.

`/api/models/estimate-memory` returns `gpuCount`, `gpuParallelism`,
`memoryBudgetScope: per-device`, `devices` and `systemMemoryMaximumMi` for a
group. Weight estimates account for sharding with headroom; KV cache/runtime
remain conservative per-card estimates. vLLM model dimensions are checked during
estimation and the pinned runtime rechecks model support before loading. A
successful estimate is not proof of successful inference.
Each `devices` entry retains live/planning counters and also returns physical
`gpuCapacityMi`/`gpuCapacitySource`; physical admission uses the inventory value.

In `replicated` mode each card receives the full weights/cache estimate, not a
shard. The estimate includes `replicaCount`; `systemMemoryMaximumMi` is the
per-copy RAM ceiling (node budget divided by copy count). `memoryRequiredMi`
and `cpuResources` apply per copy. `vllm.parallelism` is invalid in this mode,
and `minReplicas`/`maxReplicas` remain 1 per internal runtime; card count determines
the number of copies. Capabilities advertise supported `deploymentModes` centrally.

`status.replication` reports ready/desired copies and individual status. The
existing administrator-only logs endpoint accepts optional
`?replica=<internal-copy-name>` from its `replicas` response list; it checks
parent UID, child ownership and exact Pod owner UID. The response remains
bounded, and arbitrary Pod names or another activation's copies are not accepted.

Edit preserves the same activation and uses the existing optimistic revision
check. Setting one selection representation replaces the other. Stop retains the
configuration; a terminating Pod keeps its slots until allocation release.
See the [resource contract](kubernetes-resources.md) and
[administrator workflow](../administration/gpu-sharing.md#one-model-across-several-nvidia-gpus).
### Initial setup API

The temporary local setup service is separate from the authenticated Dashboard
API. `POST /setup/api/claim` accepts the displayed `claimToken` for any incomplete
setup phase and issues an independent cookie session; it does not consume the
code or evict another session. `GET /setup/api/config` requires that session and
returns current settings plus the non-secret draft from a previous completion
attempt. `POST /setup/api/complete` additionally checks its CSRF binding and
configuration, configures settings and users, then closes setup access.
Completed and legacy-completed installations cannot be reopened by either an
old code or cookie, even if credential deletion must be retried.

The public status/handoff endpoints never return saved administrator fields,
passwords or recovery codes. Passwords must be resubmitted after reopening a
partial setup; recovery credentials are returned only by successful completion.
See [first administrator setup](../installation/first-run-setup.md).

### Module parameters and local identities

Module enable/disable requests accept only a `parameters` object with fields
declared by that module in the shared catalog. Values are strings (maximum 4096
characters); the AMD profile validator retains its existing boolean normalization.
Unknown fields and invalid values receive HTTP 400 before runtime intent is
written. Hardware GPU sharing still uses its dedicated, revision-safe endpoint.

An explicit parameter map replaces the previous map, including removal of legacy
unknown fields. Omitting the map preserves saved parameters. Updates carry the
current Kubernetes resource version so concurrent edits fail rather than being
overwritten. Independently configured GPU sharing is retained by profile edits.

The existing administrator-only, CSRF-protected
`POST /api/hardware/gpu-sharing` additionally accepts optional `restoreDefaults`
for exact restoration of an unset regression baseline. It contains
`parameters: absent|present`, `gpuSharing: absent|empty`, and, for AMD only,
`validationRequest: absent|empty`. An absent map cannot contain empty fields.
The ordinary provider/node/revision/restart fields still apply. This operation
requires `mode: exclusive`, `acknowledgeSharing: false`, and converged exclusive
Device-plugin allocation (not NVIDIA DRA). The API independently checks the
current module revision, node UID and physical extended resources; NVIDIA must
have the exclusive plugin profile and no active DRA handoff. It removes only
the named fields; an absent-map request is refused if unrelated parameters
remain. Active validation, custom settings and incomplete backend transitions
are not reset. Response acceptance remains HTTP 202, not runtime completion.
The runner journals the original representation and confirms the resulting
UID/generation/spec; a lost acknowledgement remains fenced.

The physical-device form of administrator-only, CSRF-protected
`POST /api/hardware/validation` retains its existing node/boot, eligible PCI-device,
fresh-host-evidence, module-generation, busy-state and resource-version checks.
HTTP 409 now also includes one fixed `code`: `GPU_NODE_CHANGED`,
`GPU_DEVICE_UNAVAILABLE`, `GPU_EVIDENCE_STALE`, `GPU_PROVIDER_UNSUPPORTED`,
`GPU_OPERATOR_DISABLED`, `GPU_CONFIGURATION_CHANGED` or `GPU_REQUEST_CONFLICT`.
Only `GPU_CONFIGURATION_CHANGED` includes `generations.currentGeneration` and
`generations.inventoryGeneration`: positive bounded integers, or `null` when
unknown. No native error, UID, request header or arbitrary metadata is added.
Partial provider acceptance remains a rejection, not permission to replay the
request. HTTP 202 still means only accepted intent; diagnostic execution and
physical workload binding require independent observation.

The user API identifies locally managed accounts with `source: "local"`. Clients
must not require a separate `local: true` property. Regression-created accounts
record the acknowledged exact user ID before checking enabled state and roles;
cleanup independently checks that ID, local origin and protected-account status.

### Software channel operations

`GET /api/software/releases` is administrator-only, read-only and independent of
license/entitlement availability. It reads bounded public product metadata from
the fixed official repository, caches for five minutes and returns
`{releases, fetchedAt, stale, message?}`. Entries include semantic `version`,
`releaseId`, official notes URL, publication timestamp, `prerelease`, `selectable`
and an optional unavailability reason. Draft/component tags are excluded;
legacy/unverified releases are disabled. On public-network failure retained data
is explicitly stale; no implicit selection/update occurs. There is no client-
supplied upstream URL or publisher credential. See [release metadata](../development/releases.md).

`GET /api/host-management` includes each managed host's sanitized `software`
status: desired branch/tag/commit, host revision, source/applied Flux revision,
critical running image IDs, last operation, preview and previous revision.
Release-aware workers advertise `releaseCatalogVersion: 1` and the approved
commit. A checked product preview contains only fixed release/tag/manifest
identities and its validated original license record; raw API payloads/tokens
are never exported. An old worker does not gain this capability by UI inference.
Local repository paths, metadata, process IDs and credentials are not exposed.

Administrators use the existing host-operation endpoint with
`action: check-software-channel` or `apply-software-channel`. Requests carry the
normal node UID, boot ID, unique request ID, node-name confirmation and current
software `planId`, plus `softwareChannel: {kind, value}`. Apply additionally
requires `softwarePreviewId` from an unexpired check of that exact selection.
Other roles, arbitrary repository URLs, shell expressions, shortened commits,
extra fields and stale plans/previews are rejected before any write. A moved
branch is rechecked on the host and cannot silently replace the approved commit.

An upgrade-aware host advertises `upgradeAvailable` and `upgradePending`.
After **Check channel**, `software.preview.upgrade` contains `active`, the
running local model count and bounded steps (ID, title, source, target,
description, state, backup and restart flags). Only a fresh preview of the
installed channel and commit accepts `upgradeStep` with
`apply-software-channel`. It selects one maintenance step *instead of* a
channel change. Versioned IDs: `packages-v1`, `hardware-v1`, `k3s-v1`,
`network-v1`, `litellm-v1`, `ubuntu-lts-v1`. Recovery uses the same approval
contract with `confirm-network`, `restore-network` or `verify-recovery`.
The server accepts no command, backup location, credentials or override.
During recovery an installed-channel check uses the local pinned state, not
a newer branch head. The private journal is never served through this API.

The API writes a bounded `HostOperation`; the root-owned worker serializes it with
other maintenance and starts `magicstick-software-channel.service`. The browser
does not patch Flux or execute Ansible. The operation remains observable across
dashboard restarts; completed request IDs are not replayed. External-GitOps
installations report the feature unavailable. See
[software channels](../administration/updates-rollback.md) for recovery and limits.

### Other control-plane operations

Administrators configure **Mesh**, a top-level dashboard page, through the opt-in
core `private-mesh` module. No license file is required.
The typed `/api/mesh` status reports runtime availability, and `/api/mesh/<action>`
commands enforce administrator authorization and browser CSRF checks. The
backend supplies creator identity and appliance TLS trust; the browser cannot
choose upstream service credentials. See [Private Mesh](../user-guide/private-mesh.md) for
device roles, invitations, sharing limits, relay reachability and release gates.
Mesh's **Local model sharing** lists ready local chat models from vLLM, Ollama
and Realtime; the overview reports **Local models** rather than an individual
engine. Sharing uses the existing backend through LiteLLM, never a second copy.
**Join Mesh** remains visible in the Mesh view before and after setup.
Its dialog enables the module if needed, then accepts a device name and a
single-use invitation. Existing membership must be explicitly left before
joining another mesh; opening the dialog does not change anything. Invitation
tokens are cleared on close/success and are not persisted in browser storage.

The single browser frontend Deployment is presentation-only and does not receive
a Kubernetes ServiceAccount token. Its image contains the pre-built React bundle
and nginx; no HTML renderer or frontend-code ConfigMap remains. nginx proxies
`/api/*` to the dedicated `identity-system/ai-appliance-dashboard-api` Service. That API runs in
its own single-replica Deployment and uses
`ConfigMap/ai-appliance-dashboard-api`. Envoy Gateway requires a Keycloak login
for both the local and public dashboard hostnames and forwards the access token.
The terminal API route requires a Keycloak Bearer token and validates its JWT at
the edge. The API then validates every browser or terminal token against
Keycloak, trusts only the browser and CLI client IDs, and applies its own role
checks.

## RBAC

Only the API Deployment uses the ServiceAccount
`identity-system/ai-appliance-dashboard-api`; the frontend Pod disables
automatic ServiceAccount-token mounting. The API permissions are intentionally
narrow:

- read `appliances.appliance.magicstick.dev`
- read, create, patch, and update `moduleactivations.appliance.magicstick.dev`
- read, create, patch, update, and delete `appinstances.appliance.magicstick.dev`
- read, create, patch, update, and delete `modelactivations.appliance.magicstick.dev`
- read OpenClaw instances for generated credential discovery
- read Flux Kustomizations
- read Nodes, Pods, Services, Ingresses, HTTPRoutes, ConfigMaps, and Events
- read the Kubelet node-summary memory value through `nodes/proxy`, with
  read-only `metrics.k8s.io/nodes` access as a fallback
- read the DCGM exporter service proxy for live VRAM metrics
- patch only `flux-system/ai-appliance-settings`
- manage only Dashboard-created provider credential Secrets in namespace `ai`
- read only `Secret/magicstick-user-admin-client` in `identity-system` for the
  dedicated Keycloak client-credentials flow
- read only `Secret/magicstick-federation-admin-client` in `identity-system` for
  the separately scoped Keycloak federation flow
- read the non-secret `ConfigMap/magicstick-kubernetes-access-info` and the
  ServiceAccount-mounted Kubernetes CA to assemble token-free kubeconfigs

The API ServiceAccount does not have cluster-admin and does not have permission
to create workloads directly. It cannot list identity Secrets and cannot read
the Keycloak bootstrap administrator or first-run setup client Secret. A
`Recreate` deployment strategy keeps exactly one mutating API process active so
the last-administrator guard cannot race across rolling replicas.

## Public-Safe Values

Examples use only `example.local`, `example.com`, `CHANGEME`, and documented
variables or public model preset identifiers. Real domains, external repository
paths, credentials, kubeconfigs, and customer values belong in runtime settings,
runtime Secrets, or optional external overlays.

## Pipecat instances

Admin-only `POST /api/instances/pipecat` accepts `name`, `model` (chat alias),
`sttService`, `sttModel`, `language`, `ttsService`, `voice`, `ttsModel` and
`flow` (YAML up to 16 KiB). Set either service field to `litellm` to choose
the exact catalog `id`. A managed chat model can supply all three fields:
use the same ID in `model`, `sttModel` and `ttsModel` when the catalog confirms
both speech operations. STT requires `/v1/audio/transcriptions` and TTS requires
`/v1/audio/speech` in `supportedEndpoints` with the corresponding status
`ready`. Dedicated LiteLLM aliases with mode `audio_transcription` or
`audio_speech` remain valid. Either LiteLLM-backed field requires a model.
Otherwise use a direct `service:port` in `ai`; only direct TTS permits an
omitted or blank model (default `tts-1`). The two sources are independent.
The required `language` is an STT code, not a catalog choice. It starts with
an ASCII letter, uses alphanumeric segments separated by hyphens or underscores,
and is limited to 64 characters after trimming. The case and regional
subtags are passed through to the speech provider; the API does not verify
which languages the selected model accepts.
Supply access with SSO and sharing. Updates require `expectedRevision` and
retain sharing. Change grants through the access API.

The instance editor uses administrator-only `GET` and `PUT` at
`/api/instances/pipecat-<name>/pipecat-flow`. The caller must also have
access to the enabled instance. GET returns `flow` (empty means the bundled
welcome graph), `handlers` (Python source), `variables` (a JSON object encoded
as a string) and an opaque `revision`. PUT accepts `flow` and `expectedRevision`
plus the optional pair `handlers` and `variables`. Omitting both preserves them.
POST to the same URL with `/check` appended accepts the same payload and
returns `{"valid":true}` without executing or saving it. Both check same-origin
mutation protection, current admin rights, revision, graph, syntax and references.
Limits are 16 KiB each for graph and Python, 8 KiB for variables and 64 KiB for
the whole request. One merge patch updates only the changed `spec.values`
fields (`flow`, `flowHandlers`, `flowVariables`). A stale
configuration, replacement or write conflict returns 409. Status-only changes
between opening and saving do not invalidate the editor revision.
