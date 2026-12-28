# Model catalog integration

The ordinary vLLM startup wrapper fails closed if argument qualification raises
an exception; Python's normal `sitecustomize` exception handling must never let
the original unchecked invocation proceed. CPU defaults respect the actual
container quota as described in [CPU scheduling](../reference/compute-targets.md#cpu-scheduling-policy).
Bounded startup/NCCL diagnostics stay private to the model Pod; see
[troubleshooting](../administration/troubleshooting/models.md#multi-gpu-communication-or-host-memory-failures).

## Shared local-model configuration

The web client uses `LocalModelConfigurationForm` for Create and Edit of Ollama,
vLLM and Omni. `packages/contracts` defines a discriminated local-model draft;
`packages/core/local-model-configuration` loads saved intent and serializes
engine-specific create/update payloads. Shared source and memory components
contain no independent submit paths. Engine changes remount the draft while
preserving the name; asynchronous discovery and estimates discard outdated
responses. Editing retains the opening snapshot and revision across polling.

`ModelNameField` and the shared core's `modelNameError` validate local and external
creation before a request: a unique, 1–63-character DNS label with lowercase
letters, numbers and hyphens. The API validates the same syntax and maximum
length independently. Saved names remain immutable in Edit. Cover this boundary
with DISC-01 component, contract and desktop/mobile browser variants.

The existing compute-target catalog's `configuration` metadata declares source,
discovery, memory and task modes plus output-limit availability. Realtime
profiles override this policy; older installed catalogs retain the established
behavior through the shared compatibility resolver. KV options, GPU strategies,
CPU defaults and target availability continue to use their existing
catalog/API contracts.

Omni persists `engine: VLLM` plus `local.realtime` and retains its direct runtime
adapter. Common context/concurrency and CPU scheduling settings already reach
the stage plan/Pod. Ordinary KV cache, vision overrides, tensor/pipeline knobs
and MiB budgets remain rejected: enabling them requires a separately verified
stage mapping against the pinned Omni revision, not copying a UI field.
Memory estimates and exact NVIDIA-card DRA remain ordinary-model paths; Omni
uses its existing node/count placement and advisory stage-fraction/RAM plan.

Cover changes with `LocalModelConfigurationCore.test.ts`, existing model
discovery/edit/GPU/offload suites and `RealtimeModelForm.test.tsx`. The Phase 2
browser profile covers ordinary Create/Edit and engine changes; RT-01 covers
Omni Create/Edit, CPU resets and reload at desktop/mobile widths. Its installed
workflow creates Omni through the actual form with an exact request fence,
records acknowledged ownership, then checks independent Pod/catalog/inference
evidence. Fixture success is not physical acceptance.

## GitOps Patterns

Render the base:

```bash
kubectl kustomize magic-cluster/apps/ai/model-catalog
```

Advanced deployments or runtime operators commonly set:

- `AI_APPLIANCE_DEFAULT_CHAT_MODEL`
- `AI_APPLIANCE_DEFAULT_EMBEDDING_MODEL`
- `ConfigMap/ai-external-models`
- local and external `ModelActivation` resources

The public repository must keep `ai-external-models` empty and must not commit
real API keys. Store provider keys in Kubernetes Secrets created by a private
overlay, secret manager, or runtime bootstrap process.

For ordinary NVIDIA DRA groups, `local.vram`/`local.vramMi` and memory estimates
remain **per device**. The split-model Create/Edit control displays group totals:
multiply per-card estimates and the smallest selected card's rounded unreserved
maximum by the GPU count, and divide numeric/slider input by that count before
saving. The Breakdown uses the same group totals and exposes exact MiB arithmetic
in its explanations, rather than mixing per-card components with total estimates.
All exact cards are selected in one checkbox list; count follows that selection,
without a primary-card dropdown or automatic count. Missing saved identities stay
visible until explicitly removed. Preserve individual-card validation and
existing saved definitions.

Single/split NVIDIA DRA runtime changes use the existing foreground retirement
path before the new KubeAI Model is applied. The old Model must match managed
labels and the saved activation UID (with the documented legacy compatibility),
and deletion is bound to its current UID/resource version. All remaining old
Pods, including completed/terminating Pods, fence replacement. Shared claims,
download caches, saved activation identity and settings remain unchanged. This
avoids overlapping KubeAI Pod replacement with the last DRA consumer's cleanup;
it does not claim that Kubernetes 1.36's upstream DRA race has been patched.
Unchanged desired runtime fields do not trigger retirement merely because the
server added defaults or an autoscaler updated `replicas`.
KubeAI's typed updates omit an empty `args` list. Treat absent and empty arguments
as the same unchanged runtime, while nonempty arguments still require retirement.
Otherwise repeated reconciliation can replace Ollama before startup completes.
This matches the pinned [KubeAI ModelSpec serialization](https://github.com/kubeai-project/kubeai/blob/v0.23.5/api/k8s/v1/model_types.go).

The generated catalog withdraws a local route as soon as its saved activation is
disabled or deleting, or its KubeAI Model is deleting. Stale ready-replica counts
during foreground garbage collection cannot republish that route. Standalone
nonterminating KubeAI models retain their existing catalog behavior.

The estimator keeps checkpoint size separate from engine/rank planning.
vLLM GPU KV uses local TP heads (at least one head per rank; MLA remains
replicated) or local PP layers, plus separately itemized recurrent and QSA
side-cache envelopes. Ollama uses a whole-layer placement estimate with one
extra cache layer over the average as uneven-placement allowance. Runtime
reserve is based on local shard bytes; the separate 10% partition allowance
does not inflate the displayed weight count. GPU totals are Estimated, not
high-confidence runtime measurements.

The additive API `systemMemory` object contains per-Pod/per-copy serving,
startup lower/upper and recommended MiB values, worker count, CPU weights/cache,
transfer buffers, reclaimable file cache and formula notes. vLLM uses public
checkpoint shard sizes for its transfer envelope when available; Ollama
distinguishes mmap/streaming buffers from the whole GGUF file-cache envelope.
Missing weights stay unknown. NVIDIA capacity is bound to the selected/eligible
node; other uncorroborated host capacities remain unknown rather than borrowing
the NVIDIA or cluster-wide budget. The ordinary single-GPU non-offloading
resource-profile contract is unchanged.

Large PLE/N-gram tables are flagged for native placement review, not silently
moved to CPU by the estimator. Current source contracts include
[vLLM per-rank KV and local layers](https://github.com/vllm-project/vllm/blob/v0.31.0/vllm/config/model.py),
[QSA side caches](https://github.com/vllm-project/vllm/blob/v0.31.0/vllm/models/qwen4_exp/common/qsa_cache.py),
[PLE storage](https://github.com/vllm-project/vllm/blob/v0.31.0/vllm/models/qwen4_exp/common/ngram_embedding.py)
and [Ollama buffer versus mmap accounting](https://github.com/ollama/ollama/blob/v0.40.3/llm/llama_server.go).
Logical estimates do not replace native allocator profiling or cgroup peak
measurement. MEM-01/05/06 and MGPU-01/02 owning/browser selections cover formulas,
RAM defaults, manual/saved-budget retention and explicit risk admission.
Replicated copies keep their full per-copy control; host RAM/CPU are reserved
once for a split Pod or once per replicated copy. See
[model controls](../reference/model-controls.md) and
[GPU sharing](../administration/gpu-sharing.md#one-model-across-several-nvidia-gpus).

NVIDIA group eligibility uses one source for all cards: the current DRA
inventory's exact node identity and known positive physical `gpuCapacityMi`
(`gpuCapacitySource: nvidia-dra-inventory`). Keep DCGM `totalMi`/`freeMi` and
reservation budgets separate. Equal inventory cards may have different live
totals or no live sample. Different GPU models and capacities are also allowed;
the smallest unreserved/physical ceiling bounds an equal budget on every card.
Unknown inventory capacity still blocks group
selection and is checked again by API/controller admission. Older API responses
without inventory-capacity metadata use `totalMi` as a legacy fallback;
different-card grouping requires the updated API and controller. Never compare
one inventory value against another card's legacy telemetry value.

The managed NVIDIA 0.36.0 worker uses vLLM's native `--worker-cls` extension
point. It converts the saved MiB budget to a limit on each card. Native vLLM
takes its initial memory snapshot **after** bringing up CUDA, NCCL and cuBLAS.
Before profiling weights and allocating the fixed KV cache, the worker charges
its measured startup allocation plus 150 MiB of profiling headroom against
that same budget. NVIDIA compute contexts already present before launch are
excluded. If the new context cannot be uniquely identified, its footprint is
unavailable, or no budget remains, startup stops. A subsequent native memory
recalculation cannot restore the spent budget. Saved startup plans and explicit
KV byte/block overrides bypass profiling and are refused on this path.
The older rollback worker retains its unequal-card calculation. Parent
processes never initialize CUDA; exact UUID/count and
model tensor/pipeline checks remain in the child probe. Upstream contracts:
[worker selection](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/v1/worker/worker_base.py),
[memory request](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/v1/worker/utils.py),
[GPU worker](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/v1/worker/gpu_worker.py).

The NVIDIA wrapper accepts a one-card assignment for each independent copy.
For a split group it first runs a bounded native NCCL all-reduce and bidirectional
send/receive probe on the exact assigned UUIDs in a separate process group.
If default transport fails, a second probe may qualify `NCCL_P2P_DISABLE=1`
for this Pod; it also disables vLLM's custom all-reduce, which bypasses NCCL.
An explicit operator transport setting is preserved. Both probes have deadlines;
failure stops startup with a communication diagnosis. This qualification checks
communication, and still requires model readiness and real inference acceptance.
Failures also retain the last fixed probe milestone for each rank: Python/Torch
import, assignment, NCCL initialization, all-reduce, point-to-point or cleanup.
The existing authenticated log capture copies only these bounded fields into
filtered traces/JUnit before removing the test model. Native output, UUIDs and
paths remain private. These diagnostics do not skip qualification or extend
the probe deadline, and missing detail in an older run is not guessed later.
See [NVIDIA transport troubleshooting](https://docs.nvidia.com/deeplearning/nccl/user-guide/docs/troubleshooting/gpu_troubleshooting.html).

### Coordinated vLLM version policy

A new ordinary vLLM promotion must select one exact stable upstream version for
all four variants: CPU (Linux amd64 and arm64), NVIDIA CUDA, AMD ROCm and Intel XPU.
The image digest is specific to each variant; the installed vLLM version
must match across them.
vLLM-Omni has its own versioning and compatible source/base pair; an ordinary
vLLM promotion does not change it.

Before promoting to `main`, verify the published image digest and expected
architectures for each variant and review its wrapper and driver contracts.
Change the active image/source pins, runtime checksums, diagnostic images and
matching test fixtures in one PR. Require all applicable CI checks to pass
without weakening them. If a candidate image is missing or a required check
fails, hold the whole update; do not promote a subset.

After the coordinated update, test real inference on the available hardware.
Record registry/CI evidence separately from results on a device. For example,
without an Intel GPU, still include the verified XPU image in the update and
report Intel inference as **not hardware-tested**. A registry tag, image pull,
Ready Pod or successful CI run is not proof of inference. Report failed live
tests as failures, not as missing hardware. The existing split is not a
reason to downgrade running images or to split another update.

### Ordinary vLLM runtime upgrades

All four ordinary images use [vLLM 0.36.0](https://github.com/vllm-project/vllm/releases/tag/v0.36.0)
by immutable index digest: CPU and NVIDIA CUDA for Linux amd64/arm64,
AMD ROCm and Intel XPU for Linux amd64. Hardware diagnostics use the same
NVIDIA and AMD images; the isolated Mesh fixture uses the same CPU image.
The AMD source, active image and runtime checksum change together so an old
optional diagnostic result cannot pin the previous release. Check the installed
host drivers against the new CUDA 13.2.1 and ROCm 10.1 stacks. An image listing
a GPU architecture is not a successful kernel or inference test.

The offline contract checks both the earlier `qwen4_exp` and the
[Qwen4 MoE configuration](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/transformers_utils/config.py#L450-L461).
For hardware acceptance, record the running image ID and package version
and require generated text through the regular model route. Test vision
separately where offered. See the separate
[vLLM-Omni source/base pair](../reference/realtime.md#pinned-runtime-and-support-boundary)
for realtime updates.

`test_vllm_wrapper.py` is selected by MGPU-01 owning contracts in both Phase 3
and Phase 4. It checks exact groups, Tensor/Pipeline strategy, equal per-card
budgets, guarded native model probing, revision forwarding and visible failures
without a one-GPU fallback. The `vllm-runtime-contracts.yml` workflow also runs
`verify_vllm_runtime.py` in the actual pinned CPU image on Linux amd64 and arm64,
offline and without weights. It checks the native model registry/configuration,
GPU adapter argument parser and wrapper activation through the image's
`vllm serve` entrypoint. vLLM 0.36.0 exposes the CLI parser under
`vllm.entrypoints.common.cli_args`; the hardware diagnostic's deprecated
`python -m vllm.entrypoints.openai.api_server` is still checked separately.
The native checker receives the operator manifest through `--controller-manifest`
and extracts its actual KV-cache argument producer, testing both Auto and FP8
against the installed parser rather than a manually selected flag list.

vLLM 0.34.0 [removed Runner V1](https://github.com/vllm-project/vllm/releases/tag/v0.34.0).
The managed CPU path does not inject `VLLM_USE_V2_MODEL_RUNNER`. Remove an
explicit `VLLM_USE_V2_MODEL_RUNNER=0` from test configuration before switching;
the new runtime rejects it. A rollback to the reviewed **0.31.0 CPU** image still
defaults to MRV1 when no override is set. That older fallback was needed after
the native MRV2 path on AVX2 exceeded the 90-second first-inference deadline
under the same cold cache, BF16 weights, eight-core quota and RAM/KV budgets.
The [CPU thread/quota and explicit policy](../reference/compute-targets.md) still
apply. The native checker builds the real 0.36.0 CPU engine configuration and
checks the explicit KV-byte budget without loading weights. Phase 2's
`engine-create-contract` checks version/override isolation and GPU
non-interference. A cold first response through LIFE-02/ENG-01 remains a
hardware gate.

On managed 0.36.0 GPU starts, the wrapper retains the fixed KV-cache mode with
`--no-enable-extensible-kv-cache`. The new upstream default changes startup
memory accounting, so this is not forwarded as an arbitrary model option.
Both `--device-memory-utilization` and the older
`--gpu-memory-utilization` spellings are replaced by the saved per-device budget.
Native block-size selection and explicit precision remain unchanged by this
override (0.34 has a higher native default for some backends). A budget is still
not physical memory isolation; qualify the extensible cache separately with
co-resident inference and, where available, unequal-card NVIDIA groups.

vLLM 0.28 removed `--calculate-kv-scales`. The controller no longer generates
that switch for current pins. The wrapper still checks package
metadata without initializing CUDA and removes legacy saved switches on 0.28+.
The requested FP8 cache type
is retained, with checkpoint scales or upstream defaults instead of runtime
calibration. Unknown runtime versions fail explicitly rather than guessing.
See [upstream removal](https://github.com/vllm-project/vllm/releases/tag/v0.28.0)
and [0.36.0 cache configuration](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/config/cache.py).

The wrapper has a **disabled-by-default qualification backport** for the FP8
PLE pinned-host lookup in the reviewed NVIDIA 0.31.0 image. Upstream
[fix #60142](https://github.com/vllm-project/vllm/commit/b0b23a48d466712d18d390e73b62b169842f65e2)
postdates that release and copies storage bytes instead of asking Triton to
lower FP8 E4M3FN on pre-SM89 GPUs. It does not convert weights, change KV
precision, or change the model's automatic PLE CPU offload.

Only an administrator-managed test activation explicitly setting
`MAGICSTICK_VLLM_PLE_BACKPORT` to that full commit ID opts in. Native package
version, NVIDIA target and both original/result file checksums must match;
otherwise startup fails closed. The atomic changes affect only files in the
model container's writable layer and disappear when its Pod is removed.
The 0.36.0 NVIDIA image contains the [native byte-copy implementation](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/models/qwen4_exp/common/ngram_embedding.py#L674-L704).
Remove the old opt-in for new trials. If a reviewed opt-in persists during
transition, the wrapper checks that native file's reviewed hash and does not
write either patch target. Only the exact reviewed 0.31.0 files can be patched
on rollback. Ordinary starts and other engines do not apply the patch.
The normal dashboard API still rejects arbitrary runtime environment injection.

The existing MGPU-01 owning suite also checks byte-width forwarding, exact
version/checksum guards, all-files-before-write validation, idempotence and
fatal startup rejection. These are local contracts, not native GPU acceptance.
For an authorized hardware trial, compare the real pinned-UVA lookup's output
bytes for FP8/BF16/FP32, reproduce the original SM86 compilation failure as a
negative control, then require full model readiness and actual routed inference.
Record the image digest **and** effective native-source hashes for a patched run.

On 13 October 2026, one local four-RTX-A6000 trial of the official FP8
Flash-Next checkpoint passed complete startup, health and a synthetic chat
through KubeAI's shared OpenAI route with Marlin, expert parallelism and standard
model-precision KV cache. The native pinned-UVA check was byte-exact for FP8,
BF16 and FP32 and reproduced the original SM86 failure as a negative control.
Explicit FP8 KV still failed in QSA sparse attention. This finite trial is not
full Phase 3/4 acceptance, a LiteLLM public HTTPS/key test, an upstream image
publication, long-context qualification or validation of other GPU providers.

vLLM 0.34.0 has a separate [pre-SM89 QSA path](https://github.com/vllm-project/vllm/blob/v0.34.0/vllm/models/qwen4_exp/nvidia/qsa.py#L243-L252)
for FP8 KV storage. Run the same compatible Flash-Next fixture with Auto and
explicit FP8 separately before claiming that QSA works on Ampere. A different
small chat model in FP8 mode cannot prove this model-specific path.

This native CPU contract is not GPU, model-loading or inference acceptance.
Run compatible small models through the existing installed workflows after an
authorized rollout, covering single-card, split and replicated NVIDIA modes
and each other available provider. Record the actual source and image IDs.
In particular, registration of `qwen4_exp` does not establish support for the
NVFP4-packed PLE tables in every community Flash-Next checkpoint; see
[startup troubleshooting](../administration/troubleshooting/models.md#unsupported-model-architecture-or-quantization).

### Ollama runtime upgrades

CPU and NVIDIA use `ollama/ollama:0.40.21` and AMD uses
`ollama/ollama:0.40.21-rocm`, each with its published immutable index digest.
Keep the KubeAI image map, operator-owned AMD image/source/checksum and
hardware diagnostic catalog aligned. The standard image publishes Linux AMD64
and ARM64 variants; the ROCm image publishes Linux AMD64 only. These platform
manifests are availability evidence, not successful model or GPU inference.
Changing the AMD catalog image invalidates an older optional validation pin;
adoption must use the new effective image and checksum rather than keeping an
old passed result as proof of the new runtime.

Registry references, the persistent `/root/.ollama` mount, source-to-activation
alias repair, context/concurrency settings, KV-cache choices and
`OLLAMA_SCHED_SPREAD` retain their existing contract. Do not copy vLLM arguments
into Ollama or silently migrate/re-pull model data. The selected upstream still
defines these environment settings in its
[0.40.21 configuration](https://github.com/ollama/ollama/blob/v0.40.21/envconfig/config.go).

There are two upgrade boundaries to review:

- [0.34.1](https://github.com/ollama/ollama/releases/tag/v0.34.1) changes local
  Safetensors-to-GGUF creation/conversion. Magic Stick pulls existing registry
  tags; this upgrade does not add an arbitrary HF/Safetensors import path.
- [0.40.2](https://github.com/ollama/ollama/releases/tag/v0.40.2) introduced
  background upgrades of older downloaded models, retaining originals as
  backups. [0.40.3](https://github.com/ollama/ollama/releases/tag/v0.40.3) paused
  that work, and the [0.40.21 serving path](https://github.com/ollama/ollama/blob/v0.40.21/server/routes.go)
  still leaves it disabled. Do not delete old manifests or backups during runtime
  qualification. Any explicitly converted cache and rollback to an older
  image need their own test; version selection alone is not rollback proof.

The selected `test_vllm_wrapper.VllmWrapperTests` owning suite also checks the
Ollama image/diagnostic/checksum contract and writable persistent cache mount.
Existing controller tests cover alias repair, KV environment, split versus
replicated deployment, effective AMD runtime adoption and stale validation.
Existing CPU and GPU installed scenarios cover ENG-01/02/03/09,
LIFE-01/03/04/06/07, ROUTE-01/02 and LOG-01. No new user-facing runtime setting
is introduced, so their selectors and fixture settings remain unchanged.

After an authorized rollout, qualify a small registry model on CPU and each
available GPU provider. Check source-name alias repair, actual image version,
chat through the normal route, KV modes, parameter persistence, Stop/Start and
cache reuse. NVIDIA also needs one-, two- and four-card split/replicated checks
before claiming those modes accepted on the new image. Leave unrelated running
models untouched. Record native/container and hardware checks separately from
source contracts; missing Docker or occupied GPUs are not a passing live gate.

### LiteLLM gateway upgrades

The LiteLLM Deployment has one serving replica and persistent PostgreSQL.
Replacing the Pod does not roll back its database. The
[upstream migration guide](https://docs.litellm.ai/docs/proxy/database_migrations)
warns that a legacy resolver before 1.104.0 can remove tables or columns it
does not recognize. A return to the shipped 1.101.0 image with schema updates
enabled is therefore not a recovery procedure.

**Prepare the old serving version first.** The
[protected 1.101.0 component](../../magic-cluster/apps/ai/litellm/maintenance/protected-v1.101.0/kustomization.yaml)
is an explicit maintenance overlay for a **verified initialized database** and
the canonical single-replica configuration. It disables schema updates in
both the environment and the assembled LiteLLM configuration, whose
`general_settings` value takes precedence. It changes neither the image nor
the PostgreSQL StatefulSet, PVC, credentials, routes, or Mesh callback. It
adds no bootstrap or migration Job.

The operator can select the protected profiles through the **existing** Flux
owner `flux-system/app-litellm`, preserving its source, substitutions, routes,
and PostgreSQL inventory. Neither the protected profile nor the migrator is in
the default installer or runtime graph. With no per-device approval, new and
unenrolled appliances keep the original 1.101.0 bootstrap path, even if they
skip Git commits. Never apply a second copy of the LiteLLM base or point an
unenrolled device directly at a maintenance profile.

**Gate the separately authorized migration.** Passing the render contract
does not grant authority to change a database. Before any target migration:

1. Establish the exact device, source, application and database identity;
   verify normal read and write behavior. Verify that every old serving
   process and the approved rollback revision actually have schema updates
   disabled. Reconcile and inspect the protected old revision before any
   schema change. Keep the approved rollback ref pinned. An appliance can
   skip an intermediate Main commit; merge order alone is not protection.
2. Drain requests and fence writes for the backup/migration window. Keep
   the database backup private on the authorized appliance or its approved
   backup storage. Verify a real restore into an isolated copy and test old
   keys and routes there. A file checksum alone is not a restore test. Run
   the target's migration rehearsal on the copy, not on the serving
   database, because even a rolled-back rehearsal takes database locks.
3. Use the single, separately authorized [suspended migration Job](../../magic-cluster/apps/ai/litellm/maintenance/migrate-v1.112.2/job.yaml)
   with the verified target image and the documented `litellm --skip_server_startup` operation. Do
   not put a migrator on the old Pod restart path. Require success of the
   Job and independent database evidence before the new proxy serves with
   schema updates disabled. Interrupted, unknown, or half-initialized state
   must stop the transition. A fresh target-install path needs its own
   verified one-time initialization of a positively identified empty
   database; neither this component nor a disabled-update flag performs it.
4. Prove normal models, keys, authorization, nonstream/stream requests and
   the Mesh priority callback. Check the relevant existing ROUTE, KEY,
   AUTH, MESH and CHANNEL cases on the applicable layers. A real SSO,
   provider or Mesh-peer claim requires an appropriate fixture. For
   rollback, require proven compatibility with the upgraded schema or
   restore the pre-upgrade backup **with its matching protected image**.
   Account for any writes after the backup; never silently drop them by
   selecting an earlier Git revision.

On 4 December 2026 an isolated appliance test verified 1.101.0 → 1.112.1
with synthetic models and keys, loopback-compatible inference, SSE and the
actual Mesh priority callback. A separate restored database served again on
1.101.0. That test did not migrate the appliance's database or qualify a
fresh 1.112.1 installation. The tested image is affected by
[GHSA-mr5r-2ffj-28wp](https://github.com/BerriAI/litellm/security/advisories/GHSA-mr5r-2ffj-28wp).

On 7 December 2026 a separate appliance lab qualified the signed
[1.112.2 image](https://github.com/BerriAI/litellm/releases/tag/v1.112.2), pinned
to the `sha256:3c608333…` multi-platform index. It verified the protected
1.101.0 baseline, backup and actual restore to the protected old image, dry
run, forward migration, key authorization, non-streaming and SSE requests,
the Mesh callback with a local fixture, and one-time initialization of a
positively empty 1.112.2 database. This did not migrate the appliance's
serving database or establish live external-provider, SSO or remote Mesh-peer
acceptance. The digest pin supplies the identity; qualification still requires
the [upstream signing policy](https://github.com/BerriAI/litellm/blob/main/.github/SECURITY.md).

#### Per-device approval and recovery

Only an authorized host/cluster maintainer may create or change the approval
ConfigMap `flux-system/magicstick-litellm-database-maintenance`; it is not a
dashboard feature or a managed Git object. Use strings in `data`:
`schemaVersion: "1"`, `stage`, `applianceUID`, `activationUID`, and the full ready
Flux `sourceRevision`. For an existing owner also use `ownerUID`,
`initializedDeploymentUID`, and `databasePVCUID` (the bound
`ai/data-litellm-postgresql-0` claim). Observe each profile at the current
owner generation before proceeding. The controller records enrollment on the
ModuleActivation and the bound, retained PVC. Missing approval after enrollment
leaves the selected protected profile in place. If the owner or module is lost,
the retained volume blocks automatic reconstruction of the unguarded base.

| Stage | Required state and evidence | Result |
| --- | --- | --- |
| `protect` | Independently verified initialized 1.101.0, exact ready owner and gateway, matching bound PVC. | Same 1.101.0 serving, with both schema guards enabled. |
| `park-old` | Protected old version verified serving. Record `databaseSystemId`, `preMigrationSchemaSHA256` and `preMigrationLedgerSHA256` before stopping it. | Gateway scaled to zero; PostgreSQL, storage and ownership preserved; ingress fenced. |
| `prepare-fresh` | Explicit opt-in before any LiteLLM owner, Deployment, PostgreSQL StatefulSet or retained PVC exists. The fresh ModuleActivation and source must be identifiable before reconciliation. | Gateway at zero from the start; new PostgreSQL initialized without starting LiteLLM. A normal installation that already initialized 1.101.0 uses `protect` instead. |
| `serve-target` | Valid parked profile, Flux-owned fence, zero gateway pods, bound PVC, exact separately approved `migrationJobUID` and verified target `verifiedSchemaSHA256` and `verifiedLedgerSHA256`. Carry the original `preMigrationSchemaSHA256`, `databaseSystemId`, and, for an existing DB, the original ledger and `backupSHA256`. | 1.112.2 serves with schema updates disabled. The inlet fence is pruned with the parked profile. |
| `resume-old-unmodified` | Only parked old, no migration Job submitted or started, same DB identity, expected original schema **and** ledger rechecked as `verifiedSchemaSHA256` and `verifiedLedgerSHA256`. Deleting a Job does not make this a valid abort. | Protected 1.101.0 serves without changing the database. |
| `park-target`, then `restore-old` | Park the running target first, or stay parked after a failed migration. Require terminal migration Job, original archive `backupSHA256`, matching `restoredBackupSHA256`, verified original schema **and** ledger on the restored database. Preserve or explicitly reconcile writes made after the backup before restoring. | Protected 1.101.0 applies only after the actual verified restore. No downgrade from an unbacked fresh target. |

Use the [migration bundle](../../magic-cluster/apps/ai/litellm/maintenance/migrate-v1.112.2/kustomization.yaml)
outside all install graphs. Create it suspended, only on the approved device,
with the exact live UIDs and fingerprints bound as the `litellm-db-*` pod
template annotations. Check the Flux-owned database ingress policy and the
migrator's limited PostgreSQL/DNS egress, that NetworkPolicy enforcement is
effective, and that no overlapping policy, alternate service or host client
allows unrelated database writers. Kubernetes network policies are additive;
the presence of one policy is not proof of isolation. Verify no remaining
gateway pod (including terminating pods), then make and actually restore a
consistent backup into an isolated copy before allowing an upgrade job to run.
Keep backups, identifiers and credentials on approved storage; do not attach
them to a PR or log. A fresh job sets the `litellm-db-backup-sha256` and
`litellm-db-source-ledger-sha256` annotations to `none`, not dummy hashes.

The migration container has a **2 GiB** memory limit (1 CPU); the read-only
PostgreSQL check remains at 128 MiB. Rehearse the rendered Job against an
isolated restore, with its own PostgreSQL identity and credentials. Check the
admitted Pod resources **and** the running migrator's cgroup limit
(2,147,483,648 bytes), both container exits, and the resulting migration
ledger. A rehearsal with different limits or just a Ready gateway is not proof.
The source checker waits briefly for PostgreSQL to accept connections. A
wrong database, changed fingerprints or failed authentication still stop
the operation; the migration command itself is never retried.

If the earlier 1 GiB Job was OOM-killed, keep that Job, its Pod and backup.
Only after a verified `restore-old` and a new authorization, a maintainer may
select `migrationAttempt: "2"` for `park-old`. Supply the retained
`previousMigrationJobUID` and `previousRestoredBackupSHA256`, and carry them
through this attempt. Verify the protected old gateway first. The new parking
profile admits **only** the [separately named successor](../../magic-cluster/apps/ai/litellm/maintenance/migrate-v1.112.2-r2/kustomization.yaml);
it never creates it. Rehearse the new, fenced backup before starting the
successor once. Use its own Job UID, backup and new ledger for `serve-target`
or a verified restore. Neither the old job's failure nor a second failure
starts another migration automatically.

For reproducible evidence, compute the schema fingerprint using the exact
pinned PostgreSQL 16.4 client in the Job and SHA-256 of
`pg_dump --schema-only --no-owner --no-acl --no-password` output. Read
`system_identifier` from `pg_catalog.pg_control_system()`. For the ledger,
use UTC and `DateStyle=ISO,YMD`, with `psql -X -q -A -t --no-password`
and SHA-256 of the bytes from this read-only query:

```sql
COPY (SELECT id, migration_name, checksum, finished_at, rolled_back_at, applied_steps_count
      FROM public."_prisma_migrations" ORDER BY id COLLATE "C")
TO STDOUT WITH (FORMAT csv);
```

Verify the old ledger is complete; capture the new ledger, schema, retained
keys and routes independently before `serve-target`. The Job refuses an
unmatched database, changed fingerprints, an incomplete old ledger, or a
nonempty fresh database. Treat Job failure or ambiguity as stopped. Do not
use a blind second Job, hand-edit the enrolled markers, or delete Job/pod
evidence before the recovery decision. A general host/channel rollback to a
Git revision older than these guards does **not** implement database recovery.

## Application defaults and regression checks

The [generated catalog contract](../reference/model-catalog.md) defines the
per-instance OpenClaw configuration, Paperclip provider metadata and AnythingLLM
initialization. Catalog defaults must not replace explicit instance preferences
or an existing embedding index. Unknown context/output metadata uses conservative
planning limits; successful rendering does not establish physical capacity.

Keep task detection separate from application model selection. Local creation
resolves `modelType: auto` in the dashboard API, persists only the concrete task,
and asks for a manual task when metadata is inconclusive. Extend
`test_model_tasks.py`, `ModelDiscovery.test.tsx` and DISC-01 browser/live coverage
when changing this contract. Application model selectors use catalog parameters
with `type: model` and `modelType: chat|embedding`; UI filtering and API validation
must agree. AnythingLLM's initial selectors must preserve saved preferences and
embedding indexes; cover changes with `anythingllm_model_defaults.test.cjs`,
`ServicesPage.test.tsx` and MOD-06 regression checks.

Run the catalog and deployment regression suites from the repository root:

```sh
python -m unittest discover -s magic-cluster/platform/magicstick-operator/controller -p 'test_*.py'
python -m unittest discover -s magic-cluster/apps/ai/model-catalog -p 'test*.py'
python -m unittest discover -s magic-cluster/apps/ai/tests -p 'test_*.py'
node --test --test-isolation=none magic-cluster/apps/ai/tests/anythingllm_model_defaults.test.cjs
node --test --test-isolation=none magic-cluster/apps/ai/tests/hermes_dashboard_proxy.test.cjs
node --test --test-isolation=none magic-cluster/apps/ai/tests/paperclip_runtime.test.cjs
node --test --test-isolation=none magic-cluster/apps/ai/tests/pi_coding_runtime.test.mjs
```

Inference consumers declare `litellmKey` in their application or module catalog
entry. The common controller creates owner-scoped `llm_api` keys, puts them only
in managed Secrets, forwards a reference/revision to instance charts and handles
suspension, rotation and finalizer cleanup. See
[Instance inference keys](../reference/application-controls.md#instance-inference-keys).

Capability regressions must cover true, false, unknown, removed declarations and
mixed fallback groups through the native exports. Extend the existing
[model capability contract](../reference/model-catalog.md#model-capabilities), not
a parallel model-name allowlist. The current LiteLLM model PATCH endpoint updates
metadata; its legacy update endpoint does not. Removed declarations need the
canonical unknown mask because upstream merge/cost-map caches retain old fields.

Run `magic-cluster/apps/ai/tests/litellm_service_keys_runtime.py` inside the pinned
LiteLLM image with an isolated PostgreSQL database and the synthetic `fixture`
mock-response route. Copy `service_keys.py` and the catalog `controller.py` to
`/fixture/service_keys.py` and `/fixture/catalog.py`. The fixture checks actual
key generation, inference, rejected admin access, block/resume, rotation grace,
revocation, owner isolation and capability metadata updates. Use the synthetic
admin key named in that checker, never a live appliance key, and remove the
owned containers/network afterwards. This validates the native HTTP/database
boundary; controller convergence, upgrades and rollback still need a test appliance.

For an AnythingLLM image update, also run
`magic-cluster/apps/ai/tests/anythingllm_runtime.cjs` inside the selected image
with networking disabled. Mount that test directory at `/test`, synthetic storage
at `/app/server/storage`, and its `anythingllm.env` at `/app/server/.env`. Run the
native Node process from `/app/server` with `STORAGE_DIR=/app/server/storage` and
`DISABLE_TELEMETRY=true`. Seed a synthetic catalog with `default-chat` (8,192
context tokens), `selected-chat` (32,768 tokens) and `default-embedding` first.
The test checks the upstream adapters' chat, SSE and embedding requests against
an in-container HTTP fixture, then uses the native GUI settings writer to save
`selected-chat`, a 12,000-token limit and `selected-embedding`.

Change the fixture's catalog defaults, rerun `model-bootstrap.cjs`, recreate the
container with the same mounted settings file, and invoke
`node /test/anythingllm_runtime.cjs preserved`. This verifies that the bootstrap
and native restart retain user preferences. All responses and credentials in
this test are synthetic; actual model inference, controller convergence and
database upgrade/rollback acceptance require separate checks on a test appliance.

For an OpenClaw image update, run `magic-cluster/apps/ai/tests/openclaw_runtime.mjs`
inside that image with networking disabled and a synthetic `LITELLM_API_KEY`.
Mount the controller-generated `small-chat.json` (8,192-token model) and
`large-chat.json` (128,000-token model) at `/fixtures`, each selecting its matching
primary model. The checker validates the native schema, `keepRecentTokens` budgets
and model-picker defaults. This catches runtime schema changes that Kubernetes
CRD validation cannot detect.

For a Hermes image update, run `magic-cluster/apps/ai/tests/hermes_runtime.py`
through the selected image's native entrypoint with networking disabled. Mount a
rendered configuration at `/opt/data/config.yaml`, replacing only the model and
provider endpoint with `synthetic-chat` and `http://127.0.0.1:9001/v1`.
Mount the proxy file directory at `/proxy` and the test directory at `/validation`.
Set the synthetic provider context to 128,000 tokens. Use the operator's
`HERMES_UID=1000`, `HERMES_GID=1000`, `HERMES_HOME=/opt/data`, dashboard loopback
host/port and `API_SERVER_*` environment; mount `synthetic-litellm-key` at
`/var/run/secrets/magicstick-litellm/api-key` and use a synthetic gateway key. The checker
verifies native provider selection, an authenticated gateway request through an
in-container chat fixture, and the dashboard through the proxy. The Node proxy
suite separately exercises Host/Origin rejection and WebSocket forwarding.

For a Paperclip update, validate the rendered `Instance` against the selected
operator's CRD and feed it to the upstream Go resource builder. Check the effective
last values of `PAPERCLIP_BIND`, `HOST`, `PAPERCLIP_API_URL` and `NODE_OPTIONS`,
including their appearance in the generated Pod. Execute the rendered adapter
init script against the selected application filesystem; its SHA-256 and exact
source guards must pass before that patch is mounted.

Start the native server with synthetic persistent storage and `local_trusted`
loopback settings. Install the exact npm Kubernetes plugin through its real API,
then restart without networking and confirm version `2026.1001.0` is `ready`.
Run `paperclip_runtime.cjs <installed-plugin-root> <runtime-preload.cjs>` with
the image's native `--import ./server/node_modules/tsx/dist/loader.mjs` loader
from `/app`. Set `PAPERCLIP_TEST_SERVER_URL=http://127.0.0.1:3100` to include
the running server checks. OpenSSL creates a short-lived fixture certificate;
the real Kubernetes client's TLS verification stays enabled. The checker
exercises workspace realization, actual WebSocket exec, safe cwd/argument
handling, the native callback environment helper and plugin manifest loading.
The Node regression suite covers upgrading a persisted older plugin, preserving
an explicit agent model and keeping parent secrets out of plugin worker environments.

The owning `paperclip_managed_onboarding.test.cjs` checks the pinned UI overlay.
Set `PAPERCLIP_PINNED_UI_DIST` to an extracted `/app/ui/dist` from the official
AMD64 image and `PAPERCLIP_PLAYWRIGHT_MODULE` to the installed Playwright module
to run its Chromium fixture. It compares original and corrected bundles,
checking the configured model, refusal of non-catalog input and preservation of
the environment-test gate without sending a key or reaching a cloud provider.

Run `paperclip_opencode_runtime.cjs <generated-provider-config.json>` in the pinned
official OpenCode sandbox filesystem with networking disabled and UID/GID 1000.
Wrap the catalog's `paperclip-opencode-providers.json` fragment in `provider` and
provide a synthetic chat model. The checker supplies a local endpoint and
synthetic key, validates model selection, streams a native request and checks
the agent-shim launch contract. These fixtures do not establish Kubernetes
controller convergence, real-model tool use or database migration/rollback safety;
those remain test-appliance acceptance checks. If a flattened image filesystem
is used for local checks, restore its runtime environment/user explicitly and
record that the original OCI startup metadata was not exercised.

## Local speech for Pipecat

The selected chat alias always goes through LiteLLM. The model catalog
retains LiteLLM's explicit `audio_transcription` and `audio_speech` modes
and keeps them out of chat pickers. An alias whose deployments disagree on
an audio mode is not offered in a typed picker. Pipecat uses the same
catalog for the two audio selections and routes them to LiteLLM's
`/v1/audio/transcriptions` and `/v1/audio/speech` endpoints. The
instance-owned key is scoped to the chat alias and only the audio aliases
selected through LiteLLM. Direct services use their DNS name in `ai` and
never receive that key. See [configuration](../user-guide/dashboard.md#local-voice-assistants).

For managed Ollama models the operator checks the owning Model, active
replicas, source and alias digests, version and native capabilities. It
does not run inference during discovery. The catalog matches those observations
to the current activation and Model generations. The tested mapping is Ollama
0.40.21: `audio` for transcription and `speech` for synthesis. Treat other
versions as unverified. A model name, `TextGeneration` or audio input alone
does not establish that the gateway can forward the operation.

Each task also requires a positive KubeAI endpoint contract. See the
[native gateway candidate and verification procedure](../../magic-cluster/platform/ai/kubeai/speech/README.md).
The feature branch overrides only the chart's manager image. Its native
Ollama routes provide this contract; stock KubeAI v0.23.5 does not. No new
CRD features are submitted. Keep one LiteLLM chat deployment per backend.
Only advertise `supported_endpoints` shared by all live replicas of the same
activation and model digest. Read back the target and endpoint metadata
before publishing. Losing an audio capability leaves chat available.

The key manager stores explicit operation-to-alias grants in authenticated
key metadata (`magicstick_pipecat_operations`, a JSON string). The callback
checks the pair and the selected local deployment group. A chat grant
does not authorize audio, nor does an audio grant authorize chat. Changes
are blocked until read back, even when the alias set stays unchanged.
Only matching legacy preview bindings are mapped while rendering the
instance. Stored selections stay intact for rollback; reselect speech in
the previous UI for new instances created after the change.
The instance controller degrades an invalid binding and revokes its key.
