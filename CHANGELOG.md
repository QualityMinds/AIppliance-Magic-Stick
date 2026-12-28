# Changelog

Notable public changes to AIppliance-Magic-Stick should be recorded here.

Versioned entries contain curated release scope, installation links and known
limitations. Detailed pre-versioned notes are retained separately below. See the
[release procedure](docs/development/releases.md) for channels and publication.

## Unreleased

- Align the ordinary CPU, NVIDIA CUDA, AMD ROCm and Intel XPU images on
  vLLM 0.36.0. Keep the saved memory budgets and the separate vLLM-Omni runtime.
  Model recognition does not guarantee inference on a particular GPU.

- Update KubeAI to 0.23.5 with the existing audio routes. Ollama startup
  now runs the requested pull. A ready server missing both the source and
  alias reports a startup error instead of suggesting a continuing download.

- Review versioned appliance migrations after a channel change in the dashboard
  and terminal. Check model ownership, backups, network confirmation, boot and
  recovery separately. See [upgrade plans](docs/administration/updates-rollback.md#upgrade-plan).

- Load the eight Pipecat demos with their handlers and initial values, check the draft and save all three parts to the selected instance.

- Discover local Ollama speech capabilities and explain missing Pipecat options.
- Open the current Pipecat conversation in Flows Editor and save directly to that instance, with conflict protection and separate YAML export.
  One LiteLLM entry can serve chat, transcription and speech with
  independent permissions for each operation. The patched KubeAI manager uses
  the matching upstream chart and CRDs.

- Add optional Pipecat voice instances with SSO, a chat alias, separate LiteLLM transcription and speech model pickers or direct local services, free-text STT language codes, and a local Flows Editor.

- Use the same sharing modes for OpenCode as for other services: select users or
  groups, or allow all users with the required role. Existing grants are not
  broadened automatically. OpenCode stays local and SSO-only.

- Let delegated OpenCode workspace managers grant, require one-time approval for,
  or revoke project file tools using the same browser and terminal settings.
  Keep instance sharing, external access and the native server shell separate.

- Reduce Git polling on managed, commit-pinned installations to once an hour.
  Reuse a ready Flux artifact for the same commit; apply approved new commits
  without waiting for the hourly fallback. Host and Kubernetes checks keep their
  existing intervals.

- Prepare an opt-in standalone OpenCode pilot with local SSO, explicit user
  grants, an exact LiteLLM model selection, and a retained workspace per
  instance UID.
  The terminal runs separately without credentials or network egress. The
  instance is Ready only after the configured model and terminal are available.

- Retire KubeOpenCode from the app catalog, controller, model synchronization,
  and SSO routes. Upgrading requires retiring legacy instances and the module
  on the old revision first. Workspaces are not automatically deleted or migrated.

- Give the opt-in LiteLLM 1.112.2 database migrator 2 GiB. After a verified
  restore from a 1 GiB out-of-memory failure, an administrator can authorize
  one separately named attempt without deleting the failed Job or its evidence.

- Update the digest-pinned Ollama runtime to 0.40.21 for CPU, NVIDIA and
  AMD ROCm, keeping the model and hardware-diagnostic image references aligned.

- Update the pinned ordinary vLLM CPU and NVIDIA images to 0.34.0. Keep
  appliance memory budgets and the existing multi-GPU transport checks. Charge
  NVIDIA worker startup memory before sizing the fixed KV cache. Explain and
  reject unsupported explicit NVIDIA FP8 KV cache before starting a model;
  leave Auto and the precision of the model weights unchanged.
  The Qwen PLE fix is now native on NVIDIA; AMD ROCm, Intel XPU and
  vLLM-Omni retain their separate pins.

- Bring the terminal dashboard (TUI) to feature parity with the browser
  dashboard: model editing, the complete local model form (search, presets,
  hardware and NVIDIA cards, memory budgets, CPU offloading, advanced and
  Realtime settings) and runtime logs; module parameters and the full instance
  and sharing dialogs; Mesh; Kubernetes Access search and kubeconfig download;
  Users search and paging; license request and software license texts; Settings
  (Domains, Federated SSO, Network, Updates); Hardware (host preparation, GPU
  sharing, shared GPU memory, engine validation); System Status (Flux, routes,
  model cache, regression tests); and Computer power. All actions use the
  existing API and the browser's confirmations, including typed computer names.
  Downloads are saved as new local files and copies use the terminal clipboard.

- Save downloads to and import files from a USB stick at the appliance's own
  monitor. The host mounts FAT32/exFAT sticks only when a signed-in console user
  asks, for the console only and without running programs from them; it never
  offers a disk with mounted system filesystems, swap or the EFI partition, and
  **Safely remove** unmounts the stick. Existing installations receive it with
  the updated host role and console image; `dashboard_console_usb_enabled: false`
  switches it off.

- Fix network trials and rollback on systems where systemd-networkd runs
  unprivileged. Netplan's generated profiles remain readable by the network
  backend; saved network settings and credentials remain private.

- Prepare unconfigured physical Ethernet ports for DHCP on new installations,
  even when their cables are disconnected during setup. Preserve explicitly
  configured ports, Wi-Fi settings and the existing preferred route.

- Prepare a managed single-node link-failover candidate: isolate Kubernetes'
  internal address from Ethernet and Wi-Fi, and announce eligible addresses on
  their own physical links without changing the appliance hostname or SSO.
  Activate new managed installations only with matching promoted images.
  Existing installations require maintenance with a verified rollback path and
  separate link and sign-in confirmation; they are not silently migrated.

- Offer OpenCode in the pinned Paperclip on-premises onboarding flow. Select an
  available model from the Magic Stick catalog, initially using the instance's
  configured default, and use its existing LiteLLM connection without asking for
  a cloud subscription or a browser API key. Preserve Paperclip's environment
  check before agent creation.

- Add a checksum-bound local `picomatch` 4.0.7 patch for the single-branch
  repeated-extglob behavior documented in the withdrawn GHSA-fc5q-39xc-vjpf,
  with bounded matcher tests and ordinary glob/build compatibility checks.
  Preserve the upstream version, integrity and notices. Retire the expired
  advisory exceptions and keep the unfiltered registry audit mandatory.

- Bound the Dashboard API's pending connection queue to 128 so parallel
  authenticated application resources do not depend on the five-slot default.
  Keep live per-request session/instance authorization and existing HTTP framing;
  classify guard failures without private request/exception data and never send
  a second response to a disconnected peer. Add held-accept TCP controls and
  authenticated 32/64/128-module Envoy/Keycloak browser checks. Application images,
  data, models, TLS and standard Services exclusions stay unchanged; matching
  image qualification and installed acceptance remain separate requirements.

- Keep Paperclip browser SSO tokens separate from native agent credentials.
  Its catalogue now selects `forwardAccessToken: false` for the existing OIDC
  policy; other applications retain their previous forwarding. Host-only
  identity cookies, role/UID guards and revision-bound readiness stay required.
  Native agent Authorization is preserved, not stripped or converted to trusted
  board access. Application images, private data and runtime pins are unchanged.
  Owning controller and real-Keycloak/Envoy browser counterexamples cover the
  boundary; installed acceptance remains a separate rollout gate.

- Fix Pi Coding Agent startup through Kubernetes ConfigMap symlinks. Separate
  explicit CLI entry points from importable functions, verify both pinned
  executable versions before reporting installation success, and reject an
  incomplete runtime before opening the terminal. Add direct/projected CLI
  counterexamples and an isolated real-Kubernetes cold/restart contract that
  preserves workspace settings, auth and sessions. Existing image pins,
  non-root restrictions, SSO and persistent-data retention remain unchanged.

- Use the catalogued `oc` label for KubeOpenCode instance addresses. Keep the
  existing Agent, instance identity, workspace, model and upstream image pins;
  align generated local/public links, exact UID-bound SSO callbacks and the
  local certificate. This avoids OpenCode's substring-based `opencode.ai`
  detection on appliance names beginning with `ai`. Old instance addresses and
  callbacks retire; the central module URL is unchanged. Recheck the catalog
  before acknowledging a callback update, and retain strict guards during
  migration. No custom OpenCode image or authentication bypass is introduced.

- Coalesce overlapping requests for the same host at the pre-OIDC callback
  gate, including the complete route/policy and identity-readiness observation.
  Parallel application scripts no longer each trigger a separate copy of that
  check. Completed decisions are not cached; distinct hosts, current ownership,
  revision validation, per-request authorization, TLS and bounded timeouts remain
  enforced. Add 40-resource gRPC/HTTP and real-Keycloak counterexamples plus
  credential-free failure reasons. Application images and instance data are
  unchanged; a qualified Dashboard API image and live acceptance remain separate.

- Restart a logged-out application's browser sign-in instead of showing the
  instance guard's generic forbidden response. Expire only that host's owned
  access/ID cookies, use a bounded same-origin navigation redirect and clear the
  loop fence only after successful protected traffic. API requests and writes
  remain 401 without replay; real permission denials remain 403 and unavailable
  identity verification remains 503 without erasing cookies. Extend existing
  authentication checks with repeated real Keycloak logout/re-login for both
  service and UID-bound instance guards; no new campaign case is registered.

- Migrate an existing application's UID-bound SSO access even when its selected
  model is stopped or has an unknown context. Verify the current instance and
  complete old access scope, fence every backend first and use atomic resource
  UID/version preconditions. New invalid instances still get no routes, keys or
  workloads; existing ones retain the model error until it is actually resolved.

- Retain the dashboard nginx's four bounded 16 KiB large-header buffers for
  existing SSO cookie/token headers during host-only cookie migration.
  Requests exceeding the per-field or total limit remain rejected.

- Add an explicitly selected, catalog-derived Services regression with ordered
  installation/removal and SSO/public access stages.
  Include Pi Coding Agent without re-enabling deferred service workflows in
  ordinary runs; keep Hermes separate. Require exact per-entry evidence and
  identity-bound runtime removal and interruption recovery. Model integration remains
  deferred; a small owned model may be required solely to install an application.
  Preserve AnythingLLM and Qdrant persistent data during module removal, as promised by
  their keep-data contract. Allow AnythingLLM's native setup with a genuinely empty
  initial model catalog without inventing a model or replacing saved choices.
  Local/CI checks and native acceptance remain separate.
  Allow bounded cold image pulls during application and optional operator Helm
  installation. Recovery can snapshot a failed Helm install without treating it
  as healthy, and retains exact release identities when checking for late resources.
  Permit DNS-qualified native API groups with hyphens in the read-only observer,
  while continuing to reject Secrets, subresources and invalid resource paths.
- Read explicit native Keycloak attribute children for logout verification and
  the existing secret-rotation fence. A parent-only CLI projection looked empty
  and prevented the startup hook from accepting already verified callbacks.
  Cover the real pinned CLI, unchanged shell helper and refused rotation writes
  with synthetic scoped credentials; no role or authentication bypass is added.
- Clear obsolete public Flux source selectors when applying an approved commit.
  Preserve the source UID and fixed revision instead of retaining an old branch
  that prevents checkout of the new commit. Add owning role renders and a real
  Kubernetes apply counterexample; installed rollout remains separate evidence.
  Keep the exact old/new identity-wave ownership allowlist in setup strategy
  migration, so a completed bootstrap transfer also permits the next convergence.
- Split identity prerequisites and routes into ordered Flux apply waves. Keep
  fail-closed route admission active while root policies acquire current
  controller acceptance, avoiding a whole-wave dry-run bootstrap deadlock on
  fresh installations and upgrades. Add native server-side dry-run and exact
  resource-partition counterexamples without changing cookies, credentials,
  model definitions or application data.
- Isolate gateway SSO cookies by dashboard or application host and register
  exact, instance-owned login callbacks. Global logout checks the active identity
  session for later protected requests. Legacy gateway token cookies are
  migrated without deleting unrelated application cookies; users sign in again.
  Native Gateway defaults and admission guards preserve callback/authentication
  checks when route policies are missing or weakened. Backend activation requires
  a real, revision-bound admission deny probe; no additional proxy is introduced.
- The privacy policy now also covers the project's TikTok profile in both
  languages: providers, joint controllership for profile statistics, transfer
  safeguards and TikTok's privacy policy.
- Website: add a combined page with the imprint and the privacy policy below
  each other (`/social`, German `/sozial`) as the legal link for social
  media profiles. The build includes both texts from the existing legal pages,
  so there is no second copy to maintain. The imprint and privacy policy pages
  now carry the website header and footer like the other pages.
- Redesign the terminal dashboard as a text version of the browser dashboard.
  It now has the same pages in a list on the left, with the System sections,
  panels, status badges and buttons of the web interface, designed for a
  terminal 120 columns wide. A cursor moves between elements with the arrow
  keys or Tab and uses them with Enter, the bottom line is a hotkey bar for
  the current page, and dialogs open over the page. Terminals that report the
  mouse, such as SSH clients, also accept clicks and wheel scrolling. The former flat tabs
  and their `a`/`d`/`e` row shortcuts are replaced: Settings, License, Users
  and Hardware are sections of **System**, and row actions are buttons. Text
  selection with the mouse needs Shift while the dashboard is open.
- Support a mouse on the attached appliance monitor without a graphical
  desktop. A host helper turns the kernel's mouse device into mouse reports for
  the terminal dashboard, which draws the pointer itself; clicks and the wheel
  work as in an SSH terminal. Takes effect once the updated host role and CLI
  image are both installed; otherwise, or without a mouse, the monitor keeps
  working with the keyboard. `dashboard_console_mouse_enabled: false` switches
  it off.
- Add browser actions to the terminal dashboard: create and remove application
  instances, show service and instance credentials on request, change instance
  sharing (administrators), and start, stop or restart models. The create form
  sends the same request as the browser form. Stopping, restarting, removing
  and saving a sharing policy ask for confirmation first. Editing model
  settings, model logs, Mesh and Computer power remain in the browser.
- Sign the attached appliance monitor in automatically. The terminal dashboard
  no longer needs a device login from a second device, so the appliance can be
  operated at the machine itself while the network is unavailable. **Security
  note:** after this update, physical access to the attached keyboard grants
  Administrator dashboard access by default, on existing installations too.
  Administrators can lower it to Operator or Viewer or switch it off under
  **System → Settings → Local console**, in the TUI or with
  `magicstick console-access`; lower levels apply immediately and cannot be
  raised from the console itself. The console identity is accepted only on
  the cluster-internal API connection, so its secret is useless from the
  network. `x` now switches to a personal device login
  and back. The console runtime no longer requires the image registry to
  restart. Takes effect once the updated platform revision, CLI image and host
  role are installed; older combinations keep the device login.
- On OpenClaw startup, repair only the instance PVC root's expected root ownership
  using a short-lived, narrowly scoped CHOWN init container; keep the gateway
  non-root and refuse foreign owners rather than modifying their files.

- Bound ordinary automatic NVIDIA model memory planning to one eligible physical
  card, not the sum of a scheduling pool. Create/Edit sliders and recommendations
  keep that ceiling even with an older API or an invalid saved budget; the API
  rejects physically impossible single-card reservations regardless of risk
  acceptance. Preserve explicit split/replicated budgets and add existing
  MEM-01/MEM-05 API, component and desktop/mobile regression counterexamples.

- Fix HAR-07 recovery after terminal rejected/interrupted/rolled-back host
  operations. Register interrupted workers and recovery processes before their
  first writes, aggregate their exact cleanup evidence, and retain the safe
  original recovery cause instead of a generic exit-code assertion. Unfinished
  children fence later live checks; historical reports remain unchanged.

- Wait for the exact borrowed GPU configuration and its physical-inventory
  generation before HW-06 submits verification. Preserve identity, intent,
  admission and revision guards without retrying rejected writes. Retain bounded
  fixed HTTP/rejection/generation observations in Dashboard and filtered report
  exports; raw response bodies and credentials remain excluded. Extend the
  existing cases with delayed-projection and desktop/mobile counterexamples;
  native GPU acceptance and historical results remain separate.

- Complete product release delivery with an automatic exact-tag installer build
  and public image/checksum/evidence verification. Preserve the product tag and
  locked assets; append verified download links only after completion. Missing
  or failed current jobs remain incomplete, with no automatic rerun or new
  credential. The USB guide now pins verified v1.0.0 media instead of a moving
  main follower; physical installation acceptance remains separate.

- Distinguish native CodeQL language jobs from successful standalone checks
  attached to GitHub's workflow job list. Require exact source/run/job identity,
  four unique language executions and current analyses with no open findings;
  missing, duplicated, failed or incomplete evidence still blocks publication.

- Preserve an explicitly selected product version when the installer publication
  job restores its build plan. Execute both workflow planning steps in the owning
  counterexample, so fixed-version media cannot acquire a development-channel
  fingerprint between build and upload. No old installer or product tag is reused.

- Keep host-drill, preview/plan and network-restoration receipts beside the
  executing worker's journal. A later `CACHE-06` worker no longer invalidates
  the already verified root fingerprint and triggers a false `HAR-07` cleanup
  failure. New durable host receipts name their exact worker and Appliance;
  mismatched owners, unfinished receipts and altered legacy root evidence still
  block cleanup. Preserve the launcher-owned continuation path, old reports,
  Lease fencing and independent resource-restoration checks.

- Correct `GPUHOST-01` draft/revert checks to distinguish the actual kernel
  memory limit from the rounded slider draft. Extend the existing case with
  aligned, non-step-aligned and corrective desktop/mobile fixtures and negative
  control-state checks. Retain bounded numeric expected/observed draft and
  Review states in filtered traces and HTML/text/JSON/JUnit exports without
  exposing arbitrary API bodies or weakening final host confirmation. Product
  memory settings and historical results remain unchanged; native acceptance
  requires a newly qualified runner. The existing runner CI also executes the
  Phase 6 browser selection in its built Linux image.

- Adopt trunk-based main PRs and coordinated immutable image-promotion PRs, with
  an exact-source product-release workflow, independent CodeQL/finding acceptance
  and immutable annotated version tags. Add administrator version discovery and
  checked fixed-version selection to the existing host update workflow. Normal
  fresh installers resolve a verified stable release once; version-bound installer
  artifacts include tag/SHA/license identity in their media fingerprint. Preserve
  old installations, historical releases, third-party notices and per-version
  BUSL-1.1/MIT dates. No entitlement is required for version discovery or updates;
  repository settings, publication and live acceptance remain distinct outcomes.

- Keep the native companion matrix on supported macOS 15 ARM/Intel runners after
  GitHub retired macOS 14. Retain all four native targets and separate build,
  acceptance and product-publication evidence; no platform is skipped as a fix.

- Reconcile configured login callbacks before Keycloak startup succeeds after
  a local/public hostname change. Verify the existing client's exact redirect
  and origin sets and propagate failed client synchronization instead of
  reporting background success. Avoid process-1 log redirection blocked by
  stacked AppArmor labels; retain confinement, scoped permissions, credentials
  and host-limited callback paths. Existing administrative role mappings are
  read back instead of redundantly granted; missing/extra roles still require
  the existing authority. Failed steps retain fixed safe codes and retry
  decisions have an elapsed-time bound. No database reset or reinstallation is
  needed.

- Prepare a reviewed, enforcing containerd AppArmor profile before the first
  K3s start on new Ubuntu 26.04 hosts. Permit only the exact stacked container
  signal peer needed by Go/gosu; retain the upstream deny rules and unchanged
  ptrace policy. A boot-ordered loader and read-only K3s start guard reject
  disabled confinement, unknown versions, altered policy and unowned existing
  clusters. No kernel downgrade, global AppArmor exception or database reset is
  performed. Installer VM acceptance now checks both real databases and trusted
  OIDC discovery separately from Pod readiness; physical fresh-install acceptance
  remains required.

- Preserve fixed Kubernetes API reasons, HTTP status and subprocess failures in
  regression cleanup diagnostics instead of reducing them to `CLEANUP`. Allow
  at most three DELETE attempts for a confirmed conflict, with fresh UID/resource-version
  preconditions, unchanged generation/intent and a held Lease. Replacement,
  changed intent, stale reads, authorization errors and uncertain failures do
  not authorize a retry. First rejected requests remain visible after successful
  cleanup; raw stderr, response bodies and credentials are never exported.

- Bind model-finalizer registration and removal atomically to the observed UID
  and resource version. A quick create/delete/recreate cannot let an old
  controller snapshot finalize the replacement or start the old owner's runtime.
  Conflicts stop reconciliation without adopting foreign resources; other
  finalizers and the existing foreground cleanup checks remain intact.

- Retain reviewed helper-step labels, original cleanup causes and bounded
  resource observations in sanitized regression traces, Dashboard details and
  HTML/text/JSON/JUnit exports. Checkpoints preserve pending steps and the last
  cleanup observation after interruption; unknown reads, omitted history and
  unavailable captures are explicit. Credentials and raw responses stay private;
  diagnostics never replace identity-bound cleanup verification.

- Keep automatic regression preparation's CI selection independent of live
  adapters so its plain-Node entrypoint reaches validation without unsupported
  TypeScript imports. Preserve explicit blocked causes over inherited phase
  guards, and attribute unstarted live checks to a recorded preparation failure
  instead of inventing additional missing-evidence errors. Missing isolated
  coverage and unverified resource cleanup still fail closed. Existing cases
  include native-entrypoint and failed-preparation counterexamples.

- Correct GPU form checks for delayed loading and multiple same-vendor cards,
  including mobile accordion help controls. Cache regression populates an owned
  fixture and distinguishes deferred runtime, safe cache-in-use rejection and
  a missed race window. Verify read-only NVIDIA host observers by controller
  identity/template without exempting unknown or writable cache consumers.
  Security-CI discovery queries the exact deployed revision and cannot fall
  back from a newer failed attempt to an older successful run.

- Defer all product-service/application live workflows to separate regression,
  including service credentials and app ACLs. Keep isolated checks, core
  identity/license/Kubernetes/model/GPU coverage and exact old-resource cleanup.
  Saved profiles cannot reactivate excluded live work; reports name the reduced
  scope without changing historical failures. GPU-profile checks have independent
  readiness rather than depending on application fixtures.
- Offer the existing Phase 4 two-card Ollama split as a fixed Kubernetes
  diagnostic selection, separate from four-card split and independent copies.
  No new campaign cases, relaxed identity checks or longer deadlines are added.

- Preserve the first failed pinned-baseline observation and a bounded transition
  history in filtered regression traces and HTML/text/JUnit diagnostics. Include
  observation windows, anonymized object revisions, replica/image/Ready checks,
  container restarts and current/previous exits, and exact-object events. Optional
  bounded controller logs remain private and require the generated identity of
  the exact active registered full run; observer permissions are unchanged.

- Refresh the complete preflight snapshot for up to 90 seconds when pinned
  deployments or Flux are temporarily unready. Wrong sources/images, changed
  identities and observation errors still fail without retry. Retain fixed
  private pin-check diagnostics and offer the existing two-card independent-copy
  Ollama scenario (`MGPU-02`) as an exact diagnostic, without adding campaign cases.

- Keep unchanged NVIDIA Ollama runtimes running when KubeAI omits an empty
  argument list. Withdraw stopped/deleting local models from routing even while
  old KubeAI readiness remains visible. GPU-verification evidence uses native
  ResourceClaim UID/resource-version and immutable-spec identity rather than
  requiring a CRD-style generation field. Existing lifecycle and GPU cases
  cover these corrections; no campaign cases or longer deadlines are added.

- Add fixed Kubernetes diagnostic selections for the existing external-provider
  lifecycle, single/all-GPU verification, slot-consumer and four-card Ollama
  split scenarios. Preparation, exact cleanup and scoped reports remain required;
  mixed older runners cannot expand a diagnostic into a full phase.
- Separate external-model UI readiness from its request deadline and journal the
  exact acknowledged lifecycle generation before later browser failure. GPU
  verification allows a bounded, not-yet-started allocation window without
  accepting changed Claim identities or losing physical-device checks.
- Drain single/split NVIDIA DRA runtimes through regular foreground retirement
  before applying changed Pod settings. Wait for all old Pods, preserve shared
  claims, caches and saved models, and refuse foreign runtime identities.

- Defer native Hermes application workflows to a separate regression suite.
  Standard runs no longer prepare or execute Hermes instances, including from
  retained input profiles. Reports name the exclusion without passing or blocking
  Hermes checks; historical failures, cleanup and the Hermes product remain
  unchanged. Other application workflows and isolated Hermes adapter checks stay
  selected; reduced Phase 5 coverage is not full application acceptance.

- Preserve the exact NVIDIA validation allocation observed while its Job runs;
  Kubernetes may release that allocation before removing the successful Pod.
  A completed verification still needs the same Pod/Claim identities, unchanged
  claim intent, physical UUID and runtime image. Wait for KubeOpenCode's single
  native server backend after its asynchronous rollout, not only Helm readiness,
  before starting the existing application workflow. Keep native prompt HTTP
  status in the private diagnostic; do not retry failed submissions. Existing
  cases cover these regressions without adding campaign tests.

- Wait for the pinned OpenCode composer's loaded owned-model and agent controls
  before its first regression submission; a visible editor alone does not prove
  native readiness. Verify the exact old API Pod is absent before completing the
  existing license-restart check, avoiding a race with final deployment-pin
  validation. Existing Chromium and license fixtures cover both regressions;
  no campaign cases or phases were added.

- Use the pinned OpenCode application's native workspace/session composer in
  the existing KubeOpenCode regression workflow. Fence its actual UI submission
  to the owned local model and verify a fresh completed assistant turn through
  both native message identity and rendered assistant content. Keep a restarted
  KEY-04 worker's unmanaged-key receipt beside its own journal, so it cannot
  invalidate an earlier worker's verified cleanup. No campaign cases were added.

- Use Hermes' native terminal in the existing application regression instead of
  looking for a generic Send button. Verify its same-channel live model/session,
  fresh completed answer and actual UI clipboard export; clear clipboard data
  afterwards. An incompatible built-in app adapter is a harness failure, not a
  missing external prerequisite. No campaign cases or phases were added.

- Wait for the exact saved AMD profile generation and controller projection
  before the regression reload assertion, and verify the restored projection
  separately. Use the installer's opaque LiteLLM master credential in the
  disposable unmanaged-key test without assuming a user-token `sk-` prefix;
  keep header bounds, authentication and exact fixture cleanup unchanged.

- Report a failed physical GPU verification binding as a failed proof at
  `gpu-binding`, not an unavailable hardware prerequisite. Retain a bounded
  private detail code for the failed check without weakening card/claim/image
  identity checks or changing historical results. Match NVIDIA verification
  against its exact DRA pool's complete current generation, not retired or
  same-named devices in another pool.

- Prepare the real **Upstream operator rules only** AMD profile choice when the
  current explicit profile is the only advertised profile. Keep that explicit
  empty value distinct from a missing fixture; reject unchanged, unadvertised
  or unapproved changes and preserve the normal exact-restoration checks.

- Update the pinned Dashboard build/test dependencies and shared Zod validation
  library for the October security advisories. Retain strict fresh dependency
  audits and add offline downgrade guards for every affected locked copy;
  isolated checks do not replace exact-revision CI or appliance acceptance.

- Pin Envoy Proxy 1.38.7 by immutable image digest across the controller default,
  identity/setup gateways and isolated session fixture. This patch includes
  main-thread destruction of SDS secret providers during filter teardown.
  Keep gateway crash/restart assertions and exact regression cleanup fences;
  native route-churn acceptance remains required after updating an appliance.

- Verify read-only Mesh navigation against independently observed module UIDs,
  generations and complete saved configuration. Normal status reconciliation
  and list ordering no longer look like a write; actual configuration changes,
  replacements, deletions and blocked write attempts still fail MESH-01.

- Verify regression cleanup receipts per journal scope as well as for the whole
  run. Later independently cleaned workers no longer invalidate an unchanged
  root receipt. Open resources, changed receipts, live workers and unverified
  legacy evidence still fence subsequent writes; historical reports are unchanged.

- Finalize Phase 1 reports with the same per-step evidence scope in the runner
  and reporter. Core CPU/Ollama checks no longer require session, browser-fixture
  or final-preflight results from other steps. Missing selected evidence, real
  failures, cleanup fences and the complete Phase 1 layer matrix remain enforced;
  historical reports are unchanged.

- Verify regression worker termination from Linux process state, retaining a
  private bounded diagnostic and reaping orphaned children with Tini. Zombies
  cannot cause a permanent running-session fence; live or unreadable workers
  still block recovery. Kubernetes cleanup can attest an exact old terminated
  run/Job/Pod and unchanged session before using existing identity-bound resource
  recovery. Historical sessions/results are not rewritten. Process failures
  retain their original cause instead of claiming another run owns the Lease.

- Show all regression check evidence first, including runner and cleanup errors.
  Keep executable-scenario totals in a closed detail view and live evidence
  separately labelled. Missing final totals remain unavailable, not zero failures;
  100% progress means execution finished, not passed. New HTML/text exports use
  the same order without rewriting stored results or changing JSON/JUnit counts.

- Recover interrupted NVIDIA DRA-to-device-plugin transitions even when their
  completion marker was never written. Verify the managed chart, claims and
  consumers, wait for complete DRA Pod removal, then confirm real device-plugin
  capacity before restoring borrowed defaults. Cleanup deadlines retain the
  actual stalled recovery/backend stage without releasing the safety lock.

- Select fixed Phase 4 diagnostics in the Kubernetes runner: last-slot races,
  sharing reload, exact restoration or their combined remaining-case profile.
  Reuse existing serial scenarios and UID-bound cleanup. Persist selection and
  report scope; reject unsupported images/schemas instead of running a whole
  phase. Diagnostic evidence never certifies complete Phase 4 acceptance.
  Native runs refresh renamed installation-owned login URLs only when the exact
  persisted lab registration and Appliance/Node identities remain unchanged;
  previous journals and cleanup evidence are never rewritten or discarded.

- Migrate legacy setup Deployments from `RollingUpdate` to `Recreate` before
  Flux applies identity updates. Clear retained rollout fields with UID/version
  preconditions, preserving the Deployment, Pod template and setup state.
  Repeat convergence is a no-op; foreign ownership and stale writes are refused.

- Preserve the mounted Remember-me migration script during Flux post-build
  substitution, so shell variables cannot block identity and dependent Dashboard
  or regression rollouts. Add actual strict Flux build counterexamples while
  retaining strict checks for other identity resources.

- Keep identity changes in both Dashboard build and browser CI selection. Include
  the separately selected Remember-me browser coverage in catalogue validation
  without treating it as installed Phase 5 evidence. Keep subprocess test output
  in private temporary directories so the counterexamples also run in the
  read-only Linux runner image; missing proof is a failure, not a prerequisite.

- Run Phase 4 sharing and multi-GPU scenarios sequentially with independent
  execution and cleanup budgets. Preserve global timeouts and interrupted
  selections as trace-linked harness failures. Verify exact root/worker journals,
  borrowed settings and Lease release before clearing a cleanup fence or removing
  test credentials; show tests, resource cleanup and account removal separately.

- Offer Keycloak **Remember me** for seven days idle and at most thirty days.
  Unchecked sessions retain thirty minutes idle and ten hours maximum, with
  five-minute access tokens. A versioned startup migration updates untouched
  defaults through the existing bootstrap administrator and preserves custom
  policies without granting Dashboard service accounts realm-management rights.

- Keep completed regression outcomes when a report download cannot be exported.
  Report `HAR-10 / REPORT_EXPORT` separately, preserve verified cleanup, and avoid
  duplicating every step as JSON in JUnit. Step outcomes and filtered attachments
  remain available without exceeding the full campaign's download bound.

- Preserve vLLM 0.31's native transition from automatic CPU startup threads to
  single-threaded serving under a container quota. Explicit operator thread
  policies remain unchanged. Retain fixed per-rank GPU collective milestones
  in sanitized failure traces without publishing native output or GPU identities.

- Use the same explicit Float32 payload for sender and receiver in the NVIDIA
  collective preflight. Integer-filled receive buffers must not infer Int64 and
  stall an otherwise functioning host-mediated multi-GPU transport.

- Publish native companion acceptance in a bounded public GitHub check after
  all four platform builds pass. Installed regression verifies the exact commit,
  workflow attempt and platform proofs without an Appliance GitHub token;
  automatic preparation prefers that readable build over newer PR artifacts.
  Accept GitHub Actions' canonical check-ID link only when it matches that
  exact check and repository; commit, workflow-attempt and platform proofs remain
  mandatory.
  Older artifact-only builds report missing access as a prerequisite.

- Synchronize System Status browser-history checks on the URL, selected tab and
  visible panel. Keep Back/Forward in dedicated NAV-02 scenarios for desktop and
  mobile, including slowed Chromium, so one history failure does not mark the
  unrelated navigation/form assertions as failed.

- Run GPU regression scenarios from fresh exclusive installation defaults without
  requiring manually saved sharing settings. Journal missing/empty parameters,
  restore the exclusive backend before removing borrowed intent, and retain
  UID/revision and ambiguous-write cleanup fences.

- Website: the handbook pages carry the website header and footer, so the
  handbook reads as part of the site; the separate Material footer is gone.
  The header lists Licensing before Docs on every page.

- Choose non-destructive checks (the Dashboard default) or full regression with
  destructive scenarios. Persist the immutable choice through the API, Job and
  reports. Non-destructive runs use a temporary viewer, isolated inputs and
  read-only inventory checks, never prepare models or recover old resources;
  intentionally excluded steps are named separately from failures/prerequisites.

- Show regression runner activation in progress while its request is pending and
  while Kubernetes makes the runner ready. Prevent duplicate enable requests,
  retain visible errors and offer registration only after confirmed readiness.

- Keep the regression enable action available on fresh installations before the
  optional runner's test-lock permissions exist. Report that lock as unverified,
  not free; retain permission failures when registration, runtime or run history
  already exists. Polling never enables the module or starts tests automatically.

- Retry dashboard image promotion from a newly reviewed channel head after a
  confirmed concurrent push, regenerating only its pins and reference inventory.
  Content-verified runner-pin updates reuse their checked source rather than
  waiting for a nonexistent bot-push CI run. Retain exact-source image/CI checks,
  prove refreshed inventory navigation against committed source, reject failed
  checks and unexpected metadata changes, and report pending CI.

- Bind regression report reads to canonical run UUIDs, literal allowlisted
  filenames and open directory descriptors. Reject oversized or special files
  without blocking, and use exact resource/API-group comparisons in security
  test adapters. Preserve CodeQL enforcement and the private-report boundary.

- Update PyJWT to 2.15.0 in the Dashboard API and Private Mesh/companion, and
  audit both Python dependency graphs in scheduled and change-triggered CI.
  Require TLS 1.2 or newer for the optional macOS keychain CA probe without
  disabling certificate or hostname verification.

- Retain validated runtime image update patches as CI artifacts. Automatic PR
  creation is explicitly enabled only where enterprise policy permits it;
  otherwise the workflow reports the required manual review without bypassing
  policy or suppressing resolver, test, rendering or upload failures.

- Temporarily exclude experimental Omni/Realtime cases from regular regression
  selection and automatic fixture preparation. Keep their definitions for later
  reactivation and preserve historical results. Reports disclose the exclusion;
  product Omni support and ordinary Ollama/vLLM regression remain unchanged.

- Separate license regression preview, rejection and activation/persistence
  cases. Remove the competing browser request handler, accept idempotent imports,
  retain UID/revision-bound restoration receipts before postconditions, and fence
  unfinished license cleanup. Add focused live-case diagnostics without claiming
  full-phase acceptance. Commercial test fixtures include both signed edition
  entitlements and are checked against the real verifier; product license
  verification is unchanged.

- Isolate Kubernetes regression cases by role and owned test identity. Wait for
  kubeconfig copy acknowledgement, reject stale same-cluster exports, and verify
  actual private download contents instead of a success notice. Reauthenticate
  after access changes, preserve cleanup/deadline causes and fence unfinished
  UID-bound Kubernetes intent cleanup. Export does not require cluster-admin or
  the OIDC exec plugin; product permissions and TLS contracts remain unchanged.

- Separate functional regression HTTPS calls from explicit certificate checks.
  MOD-03 tests service routes in the registered connection scope instead of
  requiring public example-domain DNS during a local run. Preserve HTTP/network
  failures, strict HAR-01/bootstrap verification and UID/revision-bound cleanup.

- Keep shared regression-workflow receipts compatible with native Node type
  stripping. CI loads both real Kubernetes test/cleanup entrypoints without
  network or private inputs before allowing runner publication.

- Cover local service and application-instance hostnames with the appliance
  gateway certificate. Report incompatible application model context per
  instance instead of aborting the controller round. Phase 5 selects a separate
  native-context-compatible CPU fixture with a verified RAM budget and retains
  shared setup failure causes across browser-worker restarts.

- Keep ordinary Ollama/vLLM models in Removing until their runtime Pods have
  disappeared, including terminal or terminating Pods left by older deletion.
  Delete owned KubeAI Models in the foreground with UID/revision preconditions;
  never force-delete Pods, claims or caches to report a successful Stop.

- Select one or more regression phases in the Dashboard start dialog, including
  Phase 3 alone. Keep all phases as the default, automatic previous-run cleanup,
  and selection-bound progress/reports; reject empty or invalid selections and
  changes to an existing run's selection.

- Repair ready-service DNS for both browser and API regression probes without
  changing HTTPS origins. Observe application
  HelmReleases in their control-plane namespace and detect gateway process
  restarts during module/application route churn.
- Use Envoy Gateway 1.8.5 with explicit Envoy 1.38.6 proxy overrides, including
  setup; a source upgrade is not itself proof of installed gateway stability.
- Supervise every vLLM collective-probe rank with bounded cleanup, retain fixed
  startup diagnostics before model removal, and refuse fallback after
  unconfirmed cleanup. Preserve explicit runtime transport/thread policies.
- Classify missing GPU providers and unavailable exact-card validation as
  concrete prerequisites. Prepare NVIDIA DRA before validation, release idle
  browser pages during native GPU checks, and retain precise cleanup operations.
  Explicit recovery guards keep their originating failure across phase reports;
  genuine missing execution evidence still fails HAR-10.

- Group Model cache and Regression tests under System Status, with a second tab
  bar for Overview, GPU Operators, Flux, Network & routes and maintenance tools.
  Preserve old bookmarks, administrator restrictions and license-free regression
  access; opening tabs never starts tests or cleanup.

- Allow **Clean up previous test run** to restore retained setup access even
  after the test lock was released; explain disabled actions and retain exact
  journal/Lease ownership checks. Cleanup never starts test phases.
- Package all catalogued module manifests in the regression runner for SEC-04.
- Defer host software convergence during regression and reserve the lab through
  actual Flux readiness, so automatic image rollouts cannot invalidate a run.

- Preserve enabled idle-service baselines and absent optional module parameters
  during regression cleanup; exclude empty instance-provider modules from the
  standalone service fixture and retain serial-test failure dependencies.
- Bound default CPU-vLLM OpenMP workers by the container's real CPU quota,
  preserving explicit runtime tuning instead of increasing inference timeouts.
- Default the reviewed vLLM 0.31.0 CPU image to its classic model runner after
  reproducing the newer runner's first-response timeout on AVX2. Preserve
  explicit native policy, compiler arguments, dtype, budgets and GPU execution;
  cover the policy in Phase 2 and the real pinned-image configuration contract.
- Follow the pinned Kubernetes-login plugin's actual local callback instruction,
  validate its IdP/PKCE redirect and final callback state, and isolate mutation
  receipts when a failed regression case restarts its browser worker.
- Refuse unqualified vLLM startup after an adapter exception; retain bounded,
  private startup and NCCL diagnostics instead of hiding the original cause
  behind a later argument-parser error.
- Include enabled modules' shipped API grants in SEC-04. PERF-02 distinguishes
  expected consumer rollouts from leaked replicas and records which resource
  inventory differs after cleanup.
- Allocate separate bounded recovery journals for consecutive GPU scenarios,
  allow bodyless license-status polling through the test write guard, and
  capture Realtime readiness diagnostics before removing its owned runtime.
- Restore the original no-license state after a first test activation using
  document-only UID/revision checks; keep independent unlicensed-UI receipts.

- Start every regression execution from the beginning after automatic,
  UID/revision-bound cleanup; rename the diagnostic action to **Clean up previous
  test run**. Preserve cleanup causes across phases and report missing execution
  evidence as a harness failure. Retain historical failed reports.
- Correct per-engine GPU fixture sizing, Edit estimate requests, CPU/GPU Realtime
  selection, optional service preparation, repository-derived security checks
  and capability-specific form checks. Retain first-inference and repeated-cycle
  baseline diagnostics, including separate cache accounting.
- Accept one-card vLLM assignments for independent copies and qualify split-group
  NCCL transport with bounded native probes; a successful Pod-scoped fallback
  disables direct P2P/custom all-reduce with a visible diagnostic.

- Explicitly document license-free regression execution and report downloads;
  cover missing, expired, invalid and unavailable license states at the API and
  Dashboard, retaining administrator, disposable-lab and individual test gates.

- Disable saving unchanged, reverted or invalid domain settings and retain
  unsaved edits across refetches; the full browser regression caught the old
  always-enabled Save action.
- Initial setup accepts the displayed console code repeatedly, including in
  independent browsers, until successful completion. Expired/lost sessions no
  longer strand the wizard in `Claimed`. Partial retries prefill non-secret
  settings and administrator fields; completed installations remain closed even
  after a disconnected response or retryable credential-cleanup failure.

- The English legal notice is now `imprint.html` with the heading "Imprint",
  matching the landing page footer; the former `legal-notice.html` address is gone.
  The handbook footer links only the English imprint and privacy policy, since
  the handbook is English only; both pages keep their EN/DE switch.

### Added

- Add **Recover stale lock** to System regression tests. A confirmed,
  UID/resource-version-bound recovery restores only the old run's recorded
  resources and unchanged borrowed settings, verifies cleanup, and releases its
  expired lock without starting test phases. Active owners, missing external
  journals and changed identities remain protected with an explanation.
- Distinguish regression checks **Blocked by prerequisite** from **Blocked by
  failure**, with separate live/result counts and the original blocking check,
  reason, stage and filtered trace when recorded. Preserve the distinction in
  HTML, text, JSON and JUnit reports; cancellation and unrecorded causes
  remain separate, and unexecuted dependent checks retain the Blocked outcome.
- Add administrator-only **System → System Status → Regression tests**: run the existing
  Phase 0–8 P0 suite as one Kubernetes Job on a registered disposable test
  Appliance, show durable progress and outcomes, cancel with bounded cleanup,
  and download sanitized HTML, JUnit and filtered-trace archives. Generate test
  credentials automatically. Blocked checks retain reason, next action,
  phase/variant/layer and trace identity. Host-disconnecting maintenance drills
  require the external runner and remain explicitly Blocked internally.
- Show separate GPU-model System RAM estimates for serving, startup transfer
  buffers and reclaimable file cache. Recommend a conservative host budget for
  new multi-GPU/offloading models while preserving saved and manually edited budgets.
- Configure and edit Ollama, vLLM and experimental vLLM-Omni through one local
  model form with catalog-driven source choices and engine-specific settings.
  Share CPU controls with Omni and expose optional output limits when creating
  ordinary models. Preserve saved definitions, revision-safe edits, per-card
  multi-GPU budgets and Omni stage-memory planning.
- Detect Chat/Embedding tasks when creating local Ollama/vLLM models from
  registry metadata or tested presets. Ask for a task only when it cannot be
  detected; keep model capabilities separate from application preferences.
- Select separate initial chat and embedding models for AnythingLLM under
  **Services → Configure**. Each list shows the matching catalog models;
  saved AnythingLLM preferences and existing document indexes are preserved.
- Place ordinary vLLM/Ollama models on multiple NVIDIA GPUs on one node
  through DRA: split one runtime across the selected cards or run a full copy on
  each card behind one LiteLLM model name. Preserve per-card slots, memory budgets,
  lifecycle controls and logs. Multi-node/mixed-vendor groups and physical
  multi-GPU acceptance remain outside this source-validation scope. See
  [GPU placement](docs/administration/gpu-sharing.md#one-model-across-several-nvidia-gpus).
- Initialize new AnythingLLM installations with catalogued chat/context and
  embedding defaults, and persist native preferences across Pod restarts.
  Older installations require the documented
  [one-time settings migration](docs/administration/updates-rollback.md#anythingllm-persistent-settings-migration).
- Create Pi Coding Agent 1.0.0 instances from **Services**, with a browser
  terminal, model selection, SSO, and persistent workspaces and sessions.
  The service is optional and disabled by default. Pod initialization downloads
  checksum-verified Pi and ttyd releases and requires GitHub access. See the
  [Pi Coding Agent guide](docs/user-guide/applications.md#pi-coding-agent).
- German legal pages: `impressum.html` and `datenschutz.html` are full
  translations of the legal notice and privacy policy with the same section
  anchors. All four legal pages carry canonical and `hreflang` metadata and an
  EN/DE switch; German landing pages and every handbook page link the German
  versions. A website test fails when the two languages of a legal page drift
  apart in structure, anchors, links, numbers or update date.
- The privacy policy describes the project's Instagram, LinkedIn and YouTube
  profiles: provider, legal basis, joint controllership for profile
  statistics, US transfer safeguards and the providers' privacy policies.

### Changed

- Add a disabled-by-default, exact-version/source-checksum-bound backport of
  upstream vLLM #60142 for FP8 PLE pinned-host lookup on pre-SM89 NVIDIA GPUs.
  Preserve weight storage bytes and fail startup on a foreign runtime/source.
  The four-A6000 Flash-Next trial required standard KV cache; this repair does
  not qualify the separate FP8 QSA cache path or every model/hardware combination.
- Estimate vLLM KV cache per tensor rank or pipeline stage, including replicated
  GQA/MLA heads, recurrent state and auxiliary QSA caches. Estimate Ollama's
  layer-distributed cache separately. Size runtime reserve from local shards
  and itemize uneven placement instead of repeating full-model reserves on every
  GPU. These are planning envelopes, not measured fit guarantees.
- Update Ollama CPU/NVIDIA and AMD ROCm runtimes from 0.33.2 to 0.40.3 with
  verified immutable image digests. Align diagnostic images and AMD runtime
  adoption checksums; retain saved model settings, registry references and the
  persistent model-cache mount. GPU inference and cache/rollback acceptance
  remain separate upgrade checks.
- Update ordinary vLLM NVIDIA, CPU, AMD ROCm and Intel XPU runtimes to upstream
  0.31.0 with verified immutable image digests. Keep diagnostic and Mesh CPU
  fixtures aligned, and add a native offline CLI/model-config contract in CI.
  Adapt the removed FP8 calibration flag using the actual runtime version,
  retaining FP8 precision and compatibility with older installed images.
  Retain the separately pinned experimental vLLM-Omni runtime. Architecture
  support does not certify every quantized checkpoint or GPU combination.
- Choose physical NVIDIA GPUs in one checkbox list for Create/Edit, with the
  selected count derived from checked cards. Remove the primary-card dropdown
  and automatic-count control; retain unavailable-card reasons and exact identities.
- Show split-model GPU breakdowns in the same total scope as the VRAM calculator.
  Keep per-copy estimates, host runtime and download size in their own scopes.
- Validate local/external model names and duplicates before submission, with
  inline feedback. Enforce the 63-character label limit in the creation API.
- Reduce the local Docker regression runner to slim Node, locked Chromium
  headless shell and a smaller native Go builder. Combine source/runtime
  installation into one layer while retaining the native AMD recovery tests.
  See the [runner guide](docs/development/regression-remaining-p0.md#once).
- Build and exercise the regression-runner image in GitHub CI, including native
  recovery tests and Chromium fixtures. Use this gate for development Docker
  build verification instead of repeating builds in the agent workspace.
- Correct the regression matrix count after FreeToken removal and select the
  existing domain-settings component contract. Retain sanitized report archives
  for isolated checks so CI failures include portable diagnostics.
- Allow different NVIDIA GPU models and memory capacities in same-node DRA
  groups. Bound the evenly divided split-model budget by the smallest selected
  card's unreserved and physical capacity; preserve a full budget per copy for
  replication. vLLM applies the same MiB budget to each differently sized GPU.
- Replace shared LiteLLM administrator credentials in application instances and
  AnythingLLM with owner-scoped inference-only virtual keys. Provision keys
  durably, block suspended instances, roll workloads on rotation with a 15-minute
  grace period, and revoke keys before lifecycle cleanup completes. Remove old
  persisted AnythingLLM LiteLLM credentials at startup.

- Update Paperclip to 2026.1001.0, its Kubernetes plugin to the matching release,
  and its upstream operator to 0.19.1. Pin the application and OpenCode 1.18.21
  sandbox images by digest and replace the custom operator build with native
  loopback settings and CRD upgrade handling.
- Update Hermes operator to 0.2.0 and pin the native NousResearch runtime to
  `v2026.9.24` (agent 0.21.5) by its multi-platform image digest.
- Update OpenClaw operator to 0.40.0 and app to 2026.9.8, KubeOpenCode to 0.1.9,
  and AnythingLLM to 1.17.0. Pin application and KubeOpenCode worker images by
  digest, and update KubeOpenCode CRDs during Flux upgrades.
- Use conservative OpenCode fallback budgets of 8,192 context and 2,048 output
  tokens when model metadata is missing, including the shared Paperclip export.
- The English legal notice is now `imprint.html` with the heading "Imprint",
  matching the landing page footer; the former `legal-notice.html` address is gone.
  The handbook footer links only the English imprint and privacy policy, since
  the handbook is English only; both pages keep their EN/DE switch.

- The privacy policy, the handbook `site_url` and the landing pages' canonical,
  language-alternate and social-preview addresses name the Azure Static Web
  App as the website. GitHub Pages is no longer described as a hosting
  location; it only forwards to the website.
- The public website and handbook can send cookie-free visitor statistics to a
  self-hosted Umami instance. The tag is added at build time from the
  `extra.umami` block in `mkdocs.yml`, honours Do Not Track and is described in
  the privacy policy.
- Every handbook page now links to the legal notice and privacy policy. The
  privacy policy describes the Azure and GitHub Pages hosting, the data Umami
  actually records and its retention, and offers an opt-out button; the Umami
  tag no longer records query strings. The legal notice covers the whole
  website and adds the consumer dispute resolution statement.
- A daily Container Apps job deletes Umami visitor records after the 25 months
  stated in the privacy policy. The Umami image is pinned to 3.4.0 by digest and
  the tag no longer records URL fragments.

### Removed

- Remove the experimental FreeToken engine from model creation, Services, runtime
  builds, routing and active regression profiles. Existing definitions remain
  stoppable/removable; new starts and edits are rejected. See
  [retired engines](docs/reference/retired-engines.md).

### Fixed

- Keep regression reporting fixtures independent from an inherited failed live
  preparation. Preserve the actual preparation reason and setup stage in
  sanitized reports and the Dashboard, with separate fixture/live evidence
  counts and focused CI coverage of the failed-preparation context. A failed
  stale-lock recovery now retains and displays its fixed setup failure stage.
- Wait for polled model lifecycle controls before regression writes and retain
  validated generation receipts even when the browser action fails. Keep
  primary failures separate from cleanup fences and completed CPU checks.
- Derive regression slot expectations from physical GPU inventory, including
  full-pool and final-slot scenarios on multi-card NVIDIA nodes. Scope Hardware
  accordions by PCI identity and wait for Edit estimates before checking saved
  split/per-copy budgets. Include filtered Pod/runtime diagnostics in trace and
  JUnit reports without exporting logs or credentials.
- Keep isolated regression suites independent of live Kubernetes execution,
  credentials and preparation diagnostics. Include Git in the runner runtime
  and exercise Phase 6 channel contracts before publishing its image.
- Complete the SSO callback before checking the regression user's session;
  renew an expired session through normal sign-in before guarded operations,
  retaining exact user/role and Lease checks without replaying writes. Preserve
  the original foundation-test failure alongside a separate cleanup fence.
- Keep **Refresh tests** stable while regression progress updates automatically;
  disable it only during initial loading or a manually requested refresh.
- Discard outdated discovery responses after an engine or hardware change and
  preserve the original edit revision during polling, including Omni. Save only
  changed fields and retain custom Omni sources, images and restart state.
- Keep Omni editing and lifecycle controls available by checking the stored vLLM
  engine identifier instead of its display label.
- Verify NVIDIA multi-GPU selections using node identity and physical capacity
  from DRA inventory. Cards remain selectable when live memory totals differ or
  one card has no DCGM sample; missing capacity and wrong-node selections retain
  explicit disabled reasons.
- Show the combined VRAM budget and 100% maximum when splitting one model across
  multiple NVIDIA GPUs in Create and Edit. Convert total inputs to per-card
  reservations so models larger than one card can be configured while retaining
  each GPU's physical capacity checks and saved-model compatibility.
- Retry transient Rust toolchain download failures in the Linux/macOS Mesh
  companion builds, retaining the pinned version and failing after three attempts.
- Preserve explicit tool, vision and reasoning metadata in the canonical model
  catalog and native OpenClaw, Hermes, OpenCode and Pi configurations. Keep
  unknown capabilities distinct from false, handle fallback routes conservatively,
  and disable Pi tools on launch when the selected model explicitly rejects them.
  Use LiteLLM's current model PATCH API and mask removed declarations so cached
  metadata cannot restore them.

- Upgrade Paperclip's Kubernetes plugin on existing volumes before readiness,
  verify its compatibility patches against exact upstream hashes, preserve
  explicit internal callback URLs through the native API setting, and apply
  sandbox working directories consistently. Correct documentation that claimed
  automatic gateway bindings not implemented by the current chart.
- Configure Hermes' LiteLLM provider and Secret credential reference explicitly,
  permit its targeted LiteLLM network connection, and retain SSO access to the
  current loopback dashboard through an HTTP/WebSocket proxy. Remove the obsolete
  dashboard `INSECURE` setting and correct the documented catalog consumption.
  Forward the selected model's actual context and report Hermes 0.21.5's
  64,000-token minimum without increasing the configured model capacity.
- Apply the selected OpenClaw instance model and its compaction budget through
  an owned per-instance catalog, with native operator configuration rollouts.
  Use the new `keepRecentTokens` setting and remove reserve overrides rejected
  by OpenClaw 2026.9.8.
- Preserve KubeOpenCode instance model choices during catalog synchronization,
  remove withdrawn provider routes and roll updated configuration automatically.

## v1.1.2 - 2026-12-15

Magic Stick 1.1.2 fixes local Ollama models that could stay in **Starting**
even though the model server was already running.

### What changes

- KubeAI 0.23.5 now runs the requested model pull during startup. The
  Magic Stick audio extension for transcription and speech remains enabled.
- If a ready server lists neither the selected registry tag nor the local
  alias, the dashboard reports the missing model and a recovery step.
  LiteLLM waits for a verified alias. Healthy replicas can still serve requests.

### Upgrading

- Before switching, take a verified backup and follow the
  [upgrade and recovery guide](https://github.com/QualityMinds/AIppliance-Magic-Stick/blob/v1.1.2/docs/administration/updates-rollback.md).
- For a model stuck on the old probe, use **Stop** and **Start** after the
  upgrade. Keep the saved model and cache. Check the registry tag and
  [startup events](https://github.com/QualityMinds/AIppliance-Magic-Stick/blob/v1.1.2/docs/administration/troubleshooting/models.md#ollama-source-missing)
  if the model still fails to start.
- A completed download does not guarantee that the model fits in GPU memory.
  If warm-up fails to allocate the KV cache, reduce **Max Num Seqs** or
  the context size. This update does not change saved model settings.

[USB installation](https://github.com/QualityMinds/AIppliance-Magic-Stick/blob/v1.1.2/docs/installation/bare-metal.md)

## v1.1.1 - 2026-12-15

Magic Stick 1.1.1 adds an **Upgrade plan** to the dashboard and terminal.
Installing the release and approving maintenance are separate steps.

### Before switching from an older release

- Take a verified external backup and make sure you can reach the local console.
  If present, [retire KubeOpenCode](https://github.com/QualityMinds/AIppliance-Magic-Stick/blob/v1.1.1/docs/administration/updates-rollback.md#retire-kubeopencode-before-upgrading)
  and [save existing AnythingLLM settings](https://github.com/QualityMinds/AIppliance-Magic-Stick/blob/v1.1.1/docs/administration/updates-rollback.md#anythingllm-persistent-settings-migration)
  **before** switching. An older installation cannot run the new checks in advance.

### After installing v1.1.1

- Open **System → Settings → Updates**. On the installed channel, choose
  **Check channel** to see outstanding steps, even if you skipped a release.
  Checking the plan makes no changes.
- Review Ubuntu packages, supported kernel and driver updates, single-node
  K3s with SQLite, network changes and eligible LiteLLM database migrations.
  Confirm each available step separately with the computer name. Plan downtime:
  running models may stop and a restart may be needed. Major Ubuntu upgrades
  require separate work at the console.
- If interrupted, use **Verify recovery** before continuing. Switching the
  software channel back does not restore a database or operating system.

[Upgrade and recovery guide](https://github.com/QualityMinds/AIppliance-Magic-Stick/blob/v1.1.1/docs/administration/updates-rollback.md#upgrade-plan)
· [USB installation](https://github.com/QualityMinds/AIppliance-Magic-Stick/blob/v1.1.1/docs/installation/bare-metal.md)

## v1.1.0 - 2026-12-14

Magic Stick 1.1.0 adds local voice assistants, standalone coding workspaces
and more controls at the attached console. This release includes the changes
on main since v1.0.1.

### Before upgrading

- **KubeOpenCode has been retired.** On the old version, export what you
  need, back up your workspace, remove legacy instances and disable the
  module. Wait for removal before upgrading. Existing jobs, workspaces,
  sessions and `.oc` links are not migrated to OpenCode.
  [Upgrade instructions](https://github.com/QualityMinds/AIppliance-Magic-Stick/blob/v1.1.0/docs/administration/updates-rollback.md#retire-kubeopencode-before-upgrading)
- The protected upgrade to LiteLLM 1.112.2 is a separate, per-appliance
  maintenance operation. It requires a verified database recovery path.
  Installing this release does not automatically migrate existing databases.
  [LiteLLM migration procedure](https://github.com/QualityMinds/AIppliance-Magic-Stick/blob/v1.1.0/docs/development/model-integration.md#litellm-gateway-upgrades)

### Voice and coding services

- Enable Pipecat to create an SSO-protected voice assistant. Choose separate
  chat, transcription and speech models or use one compatible LiteLLM alias
  for all three. Speech requires matching runtime and model capabilities.
- Open the saved conversation in Flows Editor. Check and save the graph,
  restricted Python handlers and initial variables together. Eight examples
  use simulated data. Saving can interrupt active calls.
  [Voice assistant guide](https://github.com/QualityMinds/AIppliance-Magic-Stick/blob/v1.1.0/docs/user-guide/dashboard.md#local-voice-assistants)
- The optional standalone OpenCode pilot uses a local SSO address, a selected
  model and persistent workspace storage. Share access by user, group or
  minimum role. Manage file-tool approvals separately in the UI or terminal.

### Models, console and networking

- Update Ollama to 0.40.21 on CPU, NVIDIA and AMD. Standard vLLM on CPU and
  NVIDIA moves to 0.34.0. Unsupported explicit NVIDIA FP8 KV cache settings
  are rejected before startup. The AMD, Intel and Omni pins are unchanged.
- Manage models, instances, access and system settings from the terminal
  dashboard. The attached console can import and save files on supported
  USB drives.
- New installations prepare unconfigured Ethernet ports for DHCP, even
  without a cable connected. Network rollback is more reliable. The managed
  LAN/Wi-Fi discovery profile does not silently migrate existing installations.
- Flux reuses a ready artifact for an unchanged commit. The fallback Git
  check is hourly; approved new commits still trigger immediate reconciliation.

### Install or update

Use **System → Settings → Updates → Released version** to choose `v1.1.0`.
Devices pinned to older releases stay on their selected version. For a fresh
installation use the verified fixed-version installer linked from the release
page after download verification. [Installation guide](https://github.com/QualityMinds/AIppliance-Magic-Stick/blob/v1.1.0/docs/installation/README.md)

Release checks and download verification do not establish physical USB boot,
GPU inference or upgrade acceptance on every hardware configuration.

## v1.0.1 - 2026-11-19

Magic Stick 1.0.1 improves application sign-in, local application setup, and the
attached-console experience. It also improves recovery diagnostics and delivers
a fixed-version installer for this exact product release.

### Dashboard and services

- The terminal dashboard now follows the web dashboard's sections and supports
  keyboard and mouse navigation, instance create/remove actions, and model
  start, stop, and restart controls.
- Paperclip onboarding offers OpenCode with models from the Magic Stick catalog
  through the instance's existing LiteLLM connection, without requiring a cloud
  subscription. Pi Coding Agent starts correctly with projected Kubernetes
  configuration, and OpenClaw checks the ownership of its own data volume
  before starting its non-root gateway.
- KubeOpenCode instance links use the `oc` address label. Use the new link from
  the dashboard; old instance addresses are retired. The central module
  address and persistent workspaces are unchanged.
- Automatic NVIDIA model memory planning uses the capacity of one eligible card
  rather than adding together cards in a pool for a single-card reservation.

### Sign-in, upgrades, and security

- Gateway SSO cookies are scoped to their own hosts. A logged-out browser
  navigation can restart sign-in, while unauthorized API calls are not replayed.
  Sign in again if prompted after upgrading. Callback verification and startup
  ordering are improved for fresh installations and saved instances.
- The attached local console signs in automatically as administrator by default,
  including on existing installations. **Physical access to the local keyboard
  can grant dashboard administrator access.** Use **System → Settings → Local
  console** to select a lower role or disable automatic sign-in where needed.
- Approved commits clear obsolete Flux branch/tag selectors. Regression recovery
  keeps cleanup receipts tied to their owning runs, and GPU verification waits
  for the exact inventory revision. These changes do not reinterpret past reports.
- The temporary Picomatch exception is removed. The local matcher patch is
  retained, and the unfiltered npm advisory check remains mandatory.

### Install and update

Use **System → Settings → Updates → Released version** to select `v1.0.1` on
supported installations. Devices pinned to older product versions do not change
automatically. For a fresh installation, use the verified fixed-version USB
download linked from this release after media verification, and follow the
[installation guide](https://github.com/QualityMinds/AIppliance-Magic-Stick/blob/v1.0.1/docs/installation/README.md).

The Services regression remains an explicit, separate selection. Release CI
and installer integrity checks do not claim acceptance on every physical
machine, GPU, or installation path.

## v1.0.0 - 2026-11-07

### Added

- Discover verified stable product releases and optional release candidates in
  **System → Settings → Updates**, then use the existing checked, confirmed host
  update workflow to select an exact version.
- Bind normal fresh installations to one verified product tag, tag object and
  Git commit. Ansible, host management and Flux use the same approved revision;
  subsequent releases do not move an existing installation automatically.
- Publish product provenance and mandatory license assets alongside immutable
  annotated release tags. Release qualification checks the final GitOps commit,
  original tested image sources, registry hashes and supported image platforms.

### Changed

- Use `main` as the integration trunk with short-lived pull requests and a
  separate, coordinated image-pin PR. Automation does not approve or merge its
  own proposals, and a main merge is not a stable product release.
- Keep dashboard Web, API and CLI images coordinated across Linux AMD64 and
  ARM64, with a separately tested Linux AMD64 regression runner. Fixed-version
  installer media include the selected release identity in their fingerprint.
- Preserve explicit development-branch installations, saved settings, existing
  authentication and the same source/images for all licensing editions.

### Fixed

- Keep a separately attached successful Companion check from becoming a false
  fifth CodeQL language job. Native job identity and complete security evidence
  remain mandatory before release acceptance.
- Carry the selected product version through both installer build and publication
  planning, retaining the same tag, manifest, license record and artifact identity.
- Prepare enforcing container confinement before the first K3s start on new
  Ubuntu 26.04 hosts, and verify trusted identity readiness independently of
  container readiness.
- Reconcile the configured Keycloak callbacks and origins after a hostname
  change instead of reporting success with stale login redirects.
- Preserve bounded, sanitized regression diagnostics, original failure causes
  and separate all-check, executable-scenario and live-evidence totals. Model
  finalizers and cleanup retain UID/resource-version, ownership and Lease guards.

### Security and licensing

- Retain required source/dependency checks, independent CodeQL acceptance,
  protected main PRs, immutable product tags and immutable published releases.
- Magic Stick-owned source remains under BUSL-1.1 with the existing Additional
  Use Grant. For `v1.0.0`, the first-public-distribution date is **2026-11-07** and
  the MIT Change Date is **2029-11-07**. Historical version records are unchanged.
- Third-party licenses, notices and source obligations remain separate. Version
  discovery and updates require no entitlement; the existing Federated SSO
  entitlement boundary is unchanged.

### Installation and known limits

See the [installation guide](https://github.com/QualityMinds/AIppliance-Magic-Stick/blob/v1.0.0/docs/installation/README.md)
and [updates and rollback](https://github.com/QualityMinds/AIppliance-Magic-Stick/blob/v1.0.0/docs/administration/updates-rollback.md)
for the version-bound procedures.

- Select `v1.0.0` explicitly or let a normal fresh installation resolve the
  highest verified stable release once. If release verification is unavailable,
  installation does not silently fall back to a moving branch.
- Older branch-following installer downloads remain development media, not
  fixed-version `v1.0.0` installers. A separately verified fixed-version media
  build does not replace physical installation acceptance.
- CI, browser fixtures and native packaged-launch checks are distinct from
  installed-appliance, physical GPU, cross-device Mesh and customer-signing
  acceptance. Experimental engine/hardware paths retain their documented scope.
- Standard regression continues to exclude the deferred Hermes/service/
  application live workflows and experimental Omni/Realtime live cases. Those
  exclusions are not passing application or hardware evidence.
- Open distribution-specific license reviews remain visible in the
  [license audit](https://github.com/QualityMinds/AIppliance-Magic-Stick/blob/v1.0.0/docs/development/license-audit.md)
  and `licenses/release-review.json`; no legal
  approval is inferred from a green build or this release record.

## v0.1.3 - 2026-10-20

Magic Stick **v0.1.3 Early Access** adds exact-card NVIDIA model placement and
installed regression execution, and improves first setup, model shutdown and
release security checks.

### Added

- Select physical NVIDIA GPUs through DRA. Split an ordinary Ollama/vLLM model
  across selected cards or run an independent copy on each card behind one
  LiteLLM model name. Keep per-card slot and memory accounting separate.
- Run administrator regression tests inside the appliance's Kubernetes cluster
  without a product license. Select P0 phases, watch progress, clean up retained
  test state and download sanitized HTML/JUnit/trace reports. Reports distinguish
  missing prerequisites from checks blocked by an earlier failure.
- Show GPU-model host-RAM estimates separately from VRAM planning, and provide
  the optional Pi Coding Agent service with persistent workspaces.

### Changed

- Group Model cache and Regression tests under System Status, retaining old
  dashboard links. Update ordinary Ollama/vLLM runtime integration, memory
  planning and service configuration.
- Every regression execution starts from the beginning after ownership- and
  revision-bound cleanup; historical results are never reused or rewritten.
- Retain validated runtime-image update proposals as CI patch artifacts when
  enterprise policy disallows automatic PR creation. Automatic PRs remain an
  explicit option where permitted; tests, rendering and registry checks remain
  mandatory.

### Fixed

- Keep the displayed initial-setup code reusable until successful completion,
  including independent browsers, expired sessions, interrupted responses and
  retries with partially saved non-secret fields. Completed setup stays closed.
- Wait for owned runtime Pods to disappear before reporting ordinary model
  removal and freeing allocations. Preserve UID/revision checks and cleanup
  failure causes instead of force-deleting resources to report success.
- Improve regression credential cleanup, service-route discovery, Kubernetes
  access/export checks, license fixtures and causal diagnostics.
- Preserve the current main landing-page and setup changes while integrating
  develop; do not restore retired engine claims during merge resolution.

### Security

- Update PyJWT to **2.15.0** for the Dashboard API and Private Mesh/companion.
  Audit both Python requirement graphs in recurring and change-triggered CI,
  alongside the existing npm advisory checks.
- Require TLS 1.2 or newer in the optional macOS keychain CA probe, retaining
  certificate verification and hostname binding.

### Removed

- Retire the experimental FreeToken engine from creation, services, runtime
  builds and active regression profiles. Existing definitions remain stoppable
  and removable; new starts and edits are rejected.

### Installation and limits

Use the checksum-verified reduced USB installer linked from the
[installation guide](https://qualityminds.github.io/AIppliance-Magic-Stick/handbook/installation/bare-metal/).
An unchanged installer recipe can be reused across product releases. A USB
installer following `main` fetches that branch's current source at first boot;
the source tag alone does not pin a branch-following installation.

Omni/Realtime remains experimental and its cases are temporarily excluded from
ordinary regression. Intel hardware validation and unavailable external test
prerequisites remain explicit gaps. Source, browser-fixture and CI results do
not certify the complete physical GPU matrix, fresh installation, upgrade or
full installed Phase 0–8 acceptance. Final image promotion and hardware evidence
are separate. Existing legal and artifact review findings remain advisory and
are not automatically approved by this release record.

## v0.1.2 - 2026-09-25

Magic Stick **v0.1.2 Early Access** improves first installation, software
channel management and the USB installer's Wi-Fi setup.

### Added

- Manage the trusted public source channel from **System → Settings → Updates**.
  Administrators can follow `main`, `develop` or another existing branch,
  or pin a tag or commit. The host checks compatible management files and
  published dashboard images before switching.

### Fixed

- Wait for the first administrator setup to hand off to the dashboard before
  presenting the completed setup as ready.
- Keep NVIDIA-connected console output visible during first installation and
  perform the required display-driver reboot through host automation.
- Keep Ubuntu's signed `main` package pool in the reduced USB installer.
  Subiquity can therefore install its Wi-Fi support package before an Internet
  connection exists. The large optional `restricted` archive is omitted.
- Show pinned Flux source revisions as commit IDs and reject a channel switch
  when its dashboard runtime images have not been published.

### Changed

- Make the reduced Ubuntu 26.04.1 AMD64 image the default installer recipe.
  The automatic installer workflow builds that mode for `main` and `develop`;
  identical inputs reuse the existing candidate. The full ISO remains an
  explicit development option.
- Add a plain-language architecture graphic to the project website.

### Installation and limits

Use the [USB installation guide](https://qualityminds.github.io/AIppliance-Magic-Stick/handbook/installation/bare-metal/)
for the current checksum-verified installer candidate. The installer still
needs Internet access for the remaining Ubuntu packages, container images and
charts. The previous online-only image is not suitable for Wi-Fi-only setup.

The source tag freezes this version's code; a USB image that follows `main`
fetches that branch's current source at first boot. Local installer and
documentation checks cover the packaging change. A physical installation
using Wi-Fi and hardware-specific inference remain separate acceptance tests.
Existing license and third-party review findings remain visible.

## v0.1.1 - 2026-09-24

Magic Stick **v0.1.1 Early Access** is a build-reliability patch for v0.1.0.
It fixes Windows companion packaging and the optional vLLM-Omni ROCm image
pipeline. It does not change the appliance's GPU configuration or enable the
experimental ROCm Realtime path by default.

### Fixed

- Keep the dashboard lockfile byte-identical on Windows checkouts, and verify
  the companion's source inventory before expensive compilation and packaging.
- Skip the pinned Omni CUDA-only shutdown repair on HIP/CPU builds while
  retaining it on CUDA. Unexpected upstream source fails the build instead of
  silently applying an unverified patch.
- Check real ROCm/Omni imports before exporting the large image. Keep the
  offline one- and two-device stage-projection checks as separate gates.
- Replace the large pre-test GitHub Actions cache export with a branch-scoped,
  final-layer registry cache, written only after the runtime and source checks.
- Inventory the tested container's read-only filesystem without another full
  image TAR export. This avoids the observed runner disk exhaustion while
  retaining the SBOM and license-inventory checks.

### Installation and updates

Use the unchanged [online USB installer and checksum files](https://github.com/QualityMinds/AIppliance-Magic-Stick/releases/tag/installer-main-ff5fe42eb807315ead9b6a25d7ed561447e23e620975c49f578c4d752cccfd89)
and the [USB installation guide](https://qualityminds.github.io/AIppliance-Magic-Stick/handbook/installation/bare-metal/).
No new installer image is required for this patch. Its source tag freezes the
release snapshot, but the online installer follows the **current `main`**;
it is not a fully frozen offline v0.1.1 appliance.

Existing `main`-following appliances receive applicable source changes through
their normal Flux reconciliation. This release does not switch development
channels, change GPU settings or perform a manual appliance rollout. Runtime
image publication and promotion remain separate steps.

### Validation and scope

- The [companion build](https://github.com/QualityMinds/AIppliance-Magic-Stick/actions/runs/36031460641)
  passed on Windows x64, Linux x64, macOS x64 and macOS ARM64 at `9697ad3`.
- The [complete ROCm build](https://github.com/QualityMinds/AIppliance-Magic-Stick/actions/runs/36044508854)
  passed at `070e8c8`, including real imports, offline stage contracts,
  filesystem inventory and image publication. The resulting development
  candidate is recorded by immutable digest in the
  [patch evidence report](https://github.com/QualityMinds/AIppliance-Magic-Stick/blob/v0.1.1/docs/development/reports/release-v0.1.1-2026-09-25.md).
- Release preparation validates metadata, immutable license records and curated
  notes. The draft-release workflow separately requires successful Public
  release checks for the exact tagged commit on `main`.
- These results are **build and contract evidence**, not new GPU/audio inference
  acceptance. No hardware smoke test was rerun for this patch, and no ROCm image
  is promoted into the default runtime catalog by these changes.

The [v0.1.0 limitations](https://github.com/QualityMinds/AIppliance-Magic-Stick/releases/tag/v0.1.0)
remain applicable. Third-party license findings remain advisory review work,
not blanket distribution approval. Magic Stick-owned source retains its
[BSL 1.1 terms and Additional Use Grant](https://github.com/QualityMinds/AIppliance-Magic-Stick/blob/v0.1.1/LICENSE);
the first-public-distribution date of these already public development fixes
is preserved separately from the GitHub Release publication on 25 September 2026.

## v0.1.0 - 2026-09-24

Magic Stick's first versioned **Early Access** release brings installation,
local AI inference and day-to-day administration together in one dashboard.
This is a baseline for evaluation on your own infrastructure, not a promise of
universal GPU/model compatibility or production acceptance for every feature.

### Highlights

- **Install without a local build.** Download the existing Ubuntu 26.04.1 AMD64
  online USB installer, verify its checksum and write it with a raw-image USB
  writer. The installer includes network/mirror configuration and protected
  first-administrator setup; no shared dashboard password is supplied.
- **Manage models in one place.** Ollama, vLLM and FreeToken use the common model
  workflow on eligible hardware, with engine-specific configuration, resource
  planning, Start/Stop/Restart, editing and pod logs. LiteLLM provides the shared
  OpenAI-compatible inference entry point.
- **Understand and manage the hardware.** View CPU/GPU memory and allocation
  slots, configure supported AMD DRA or NVIDIA time-slicing modes, and use
  optional engine validation. Strix Halo preparation and shared-memory controls
  remain an explicit hardware-specific path.
- **Operate the appliance.** Manage local users, groups, applications, API access,
  network settings, model caches, host preparation and power actions. Native
  Ubuntu security maintenance has a configurable policy; automatic computer
  restarts are not enabled by default.
- **Connect users and devices.** Resource Sharing and opt-in Private Mesh are
  core features. Federated SSO requires a valid license activation; the canonical
  license terms determine production-use eligibility.
- **Follow one handbook.** The English Markdown guides and searchable website
  share a source, with installation walkthroughs, reviewed dashboard screenshots,
  architecture diagrams and separate technical references.

### Download and install

- [USB installation guide](https://qualityminds.github.io/AIppliance-Magic-Stick/handbook/installation/bare-metal/)
- [Existing online installer and verification files](https://github.com/QualityMinds/AIppliance-Magic-Stick/releases/tag/installer-main-ff5fe42eb807315ead9b6a25d7ed561447e23e620975c49f578c4d752cccfd89)
- [Download the AMD64 .img](https://github.com/QualityMinds/AIppliance-Magic-Stick/releases/download/installer-main-ff5fe42eb807315ead9b6a25d7ed561447e23e620975c49f578c4d752cccfd89/magicstick-installer-main-amd64-online-ff5fe42eb807315e.img)
- [Download its SHA-256 file](https://github.com/QualityMinds/AIppliance-Magic-Stick/releases/download/installer-main-ff5fe42eb807315ead9b6a25d7ed561447e23e620975c49f578c4d752cccfd89/magicstick-installer-main-amd64-online-ff5fe42eb807315e.img.sha256)

The image is **1,722,220,544 bytes (about 1.60 GiB)**. Its SHA-256 is
`b03edf5aa58600fa740d66a0c85efb6488058b8e9adc20c10a57ccd047f37636`.
It is reused unchanged, not rebuilt or renamed for this release. Its original
build manifest and integrity evidence remain on the linked installer release.

Internet access is required for packages, container images, charts and model
downloads. Back up the target computer before installation. The product tag
freezes the source snapshot; this installer bootstraps the **current `main`**
channel, not a fully frozen v0.1.0 appliance. See
[release channels and pinning](https://qualityminds.github.io/AIppliance-Magic-Stick/handbook/administration/updates-rollback/#release-channels).

### Validation and known limitations

- On 24 September 2026, the project owner reported a successful online
  installation and confirmed the release smoke test: dashboard login, model
  start, an API request, log viewing and model stop. These are owner-reported
  appliance results, not tests rerun by the release automation; no complete
  per-engine/per-GPU matrix or independent test logs were supplied.
  See the [acceptance record](https://github.com/QualityMinds/AIppliance-Magic-Stick/blob/v0.1.0/docs/development/reports/release-v0.1.0-2026-09-24.md).
- Source/release checks and browser tests use their documented scopes. Browser
  fixtures do not establish real GPU inference, identity-provider recovery or
  multi-appliance Mesh acceptance. The broader acceptance and artifact-review
  items remain visible in the
  [release checklist](https://github.com/QualityMinds/AIppliance-Magic-Stick/blob/v0.1.0/docs/development/release-checklist.md)
  and [audit](https://github.com/QualityMinds/AIppliance-Magic-Stick/blob/v0.1.0/docs/development/license-audit.md).
- Hardware and model compatibility depend on the selected engine, architecture,
  drivers and runtime. FreeToken uses its restricted NVIDIA capability policy
  and whole-GPU allocation; it does not use AMD GPUs or NVIDIA time-slicing
  slots. See the
  [versioned compatibility reference](https://github.com/QualityMinds/AIppliance-Magic-Stick/blob/v0.1.0/docs/reference/compatibility.md).
- GPU sharing does not add VRAM or provide hard per-model memory isolation.
  Memory estimates and reservations are not proof that every workload fits.
- Realtime is a separate experimental vLLM-Omni path. Chat API compatibility is
  not a claim of Realtime support in Ollama or FreeToken. Only the configured
  NVIDIA Realtime profile has a bundled runtime image in this baseline.
- There is no appliance-wide one-click backup/restore or factory reset. Platform
  reconciliation does not upgrade the Ubuntu release. Backups and hardware-
  specific recovery plans remain the administrator's responsibility.

### Release channels and licensing

`main` remains the default installation/release channel. `develop` starts from
the v0.1.0 source baseline for explicit development opt-in; existing appliances
are not switched. A source update on `main` is already eligible for Flux
reconciliation, independently of creating a GitHub Release. This release does
not perform a manual appliance rollout or promote new runtime image digests.

Magic Stick-owned source uses
[BSL 1.1 and its Additional Use Grant](https://github.com/QualityMinds/AIppliance-Magic-Stick/blob/v0.1.0/LICENSE).
The version's publication/Change Date is retained in
[LICENSE-RELEASE.json](https://github.com/QualityMinds/AIppliance-Magic-Stick/blob/v0.1.0/LICENSE-RELEASE.json).
Third-party components and models keep their own terms. Open legal, notice and
artifact reviews remain advisory review work, not fabricated approvals or a
blanket distribution clearance.

## Pre-versioned development

The following notes retain the development history before v0.1.0. They are not
pending changes or an acceptance checklist; versioned release notes above define
the reviewed release scope and its known limitations.

### Added

- Release preparation skill and local metadata helper, with immutable per-version
  date records, curated notes and an explicitly requested GitHub release draft.
- Real Chromium dashboard smoke tests for desktop/mobile navigation, roles,
  model start/stop, conflicts and logs, using isolated API fixtures.
- Weekly reviewed image-update proposals for Odysseus, Chroma and ntfy, targeting
  develop without automatic merges or appliance changes.

- Weekly and on-change license audit CI with hash-verified upstream evidence,
  dependency drift checks, source SBOMs, per-architecture dashboard image
  inventories and explicit release-readiness gates. kdns is recorded as
  MIT-declared with an incomplete upstream copyright/license notice.

- Opt-in Private Mesh implementation under System Settings: signed device
  enrollment, consume-only companion source, scoped LiteLLM model/key sync,
  loop-resistant local vLLM exports, remote limits and trusted queue priorities.
  Membership, signed rosters and model allow-lists protect shared inference.
  Consume-only laptops use signed invitations.
  End-to-end/network and platform-release gates are tracked in
  [Private Mesh](docs/private-mesh.md); source availability is not a rollout claim.

- Administrator-only **System → Updates** for per-computer Ubuntu update policy,
  daily UTC maintenance windows, manual checks/installations, held-package
  visibility and restart status. Ansible enables native unattended security
  updates by default, preserves saved policy, excludes the kernel/GPU stack and
  coordinates updates with other host maintenance. Automatic restarts remain
  disabled unless explicitly enabled.
- GPU compatibility diagnostics with an opt-in Strix Halo profile, separate
  Ollama/vLLM smoke-test gates, validated runtime-image pins and unified-memory
  accounting that does not count shared system RAM twice.
- One post-install, Ansible-backed host-preparation workflow for new and
  existing appliances, with reviewed package plans, explicit administrator
  consent, persistent progress and post-reboot verification.
- A bounded hardware experiment mode for unreviewed GPU combinations, plus
  administrator-only dashboard restart and shutdown actions with exact-host
  confirmation and replay protection. Mixed-GPU acceptance remains a separate
  hardware test, not an automatic support claim.
- Release-owned public license trust distribution alongside preserved local
  issuers, automatic support for upgrades from an empty legacy store,
  conflict/retirement checks and a nonempty-public-key release gate.
- BSL 1.1 source-available code with an Additional Use Grant, a group-wide
  EUR 2,000,000 annual-revenue threshold and MIT Change License after three years.
  Free, Free Registered and Commercial editions share one source tree and images.
- Offline Ed25519 license files, separate issuer tooling, admin-only React/CLI/TUI
  management, Kubernetes persistence and replacement conflict protection.
  Federated SSO is the only feature requiring a signed license file.
- Core instance sharing with stable user/group allow-lists, live authorization,
  fail-closed gateway guards, a basic-user launchpad and dashboard/CLI management.
- Dashboard-managed federation for multiple OIDC or SAML providers, metadata
  validation, exact claim/attribute-to-role mappings, redacted secret handling,
  local-login recovery and fail-closed entitlement enforcement.

- Fail-closed one-command installation wrappers for dedicated Ubuntu 24.04
  hosts and existing Kubernetes clusters from Bash or PowerShell 7, including
  read-only preflight modes and First-Run Setup initialization.
- A local-network-only first-run wizard with physical-console claim code,
  mDNS-independent IP access, and one-time administrator provisioning.
- `ApplianceSetup` lifecycle state and fail-closed legacy migration behavior.
- GitHub Pages landing page with legal notice and privacy policy.
- Public support, maintainer, and governance documentation.
- A Git-owned application catalog and per-application Helm charts for runtime
  `AppInstance` resources.
- An administrator-only dashboard user-management tab for local Keycloak users,
  including search, access-level assignment, enable/disable, temporary-password
  reset, and protected deletion.
- CPU-backed local vLLM inference with a target-aware dashboard selector,
  cross-architecture smoke preset, and an extensible compute-target catalog.
- Shared 60-second Node Feature Discovery plus hardware-triggered, pinned
  NVIDIA, AMD, and Intel GPU operators with preflight, conflict protection,
  retained restart state, allocatable-resource readiness, and dashboard status.
- AMD ROCm and Intel XPU vLLM targets with vendor-specific KubeAI profiles,
  automatic Intel `xe`/`i915` resolution, and availability-gated model controls.
- Ollama as a second KubeAI inference engine with engine-aware dashboard
  controls, CPU/NVIDIA/AMD profiles, a portable Qwen2.5 smoke preset, persistent
  model cache, and target compatibility enforcement.
- Portable, backend-optimized Qwen3.5, Qwen3.6, and Qwen3.8 model presets with
  pinned Ollama Q4/Q8 tags, supported vLLM BF16/FP8/GPTQ/AWQ artifacts, and a
  Qwen3.5 4B capacity tier between the 2B and 9B models.
- Catalog-controlled precision and quantization choices per inference engine
  and compute target. The dashboard selects only allowlisted artifacts, applies
  their checkpoint and memory plan, and reports the resolved artifact in model
  status and installed-model cards.
- Administrator-managed, SSO-bound Kubernetes access with Viewer, narrow
  Magic-Stick Operator, and explicit Cluster Administrator levels, plus
  token-free OIDC kubeconfig downloads for local or brokered Keycloak users.

### Changed

- Installation defaults consistently track main; the Linux wrapper preserves
  explicit branch selection instead of pinning every installation to a commit.
  Development builds use develop with separate image aliases. Existing fixed
  installations require an explicit channel switch.
- Odysseus application defaults and companion services now use an immutable
  image lock. Explicit application-image overrides remain supported.
- Current host-vault paths and local/private Docker-context exclusions are
  covered; Markdown-only dashboard edits and unrelated tool edits no longer
  trigger the affected image builds.
- Marketing collateral moved to AIMS-000 in Team-Innovation with preserved
  source files and checksums. Removed unused historical dashboard images and
  stopped shipping presentation packages in Pages; current handbook captures remain.

- Fresh USB installations now use checksum-pinned Ubuntu 26.04.1 with its
  native Generic kernel and interactive APT mirror selection (country-mirror
  suggestion with a manual URL override). Existing Ubuntu 24.04 installations
  are not upgraded in place.
- New K3s installs pin `v1.36.4+k3s1`; NVIDIA GPU Operator moves to `v26.7.0`
  with containerd 2.x runtime drop-ins and driver `595.91.07`. Pre-Turing NVIDIA
  hardware requires a separate legacy-driver plan. AMD `v1.5.1` and Intel
  `0.36.0` remain the current stable pins. Ubuntu 26.04 Strix Halo preparation
  is a separate experimental profile; hardware acceptance remains outstanding.

- The browser dashboard now groups Settings, License, Users, and System Status
  under one primary **System** navigation item, with role-aware category tabs
  and redirects for the former direct hashes.
- The React frontend is now the standard dashboard at the existing local and
  public root URLs, using the original Service and OIDC routes. Shared API,
  CLI/TUI, first-run handoff and runtime resources remain unchanged.
- The pinned Ollama CPU/NVIDIA and ROCm server images now use release `0.33.2`
  so the bundled runtime can parse the Qwen3.5, Qwen3.6, and Qwen3.8 formats.
- Existing local `ModelActivation` resources remain compatible: when
  `spec.local.artifact` is absent, the selected preset variant resolves its
  declared `defaultArtifact`. Unknown artifact IDs fail closed.

- Instance creation in the dashboard now uses a two-step dialog that lists all
  catalogued types, explains missing modules for unavailable types, and then
  shows only the selected available instance configuration.
- The dashboard overview now lists complete local, public, and direct URLs for
  modules and app instances, including accepted Gateway API `HTTPRoute` hosts.
- Public documentation is being aligned with runtime CRs, catalog-driven modules,
  derived instance hostnames, and dashboard-managed settings.
- `AppInstance` now uses `spec.application` and `spec.values`; the Magic Stick
  Operator creates one Flux HelmRelease per instance instead of rendering app
  workloads in controller code.
- New appliances are accelerator-neutral. KubeAI is activated on demand by CPU
  or GPU local models, the NVIDIA GPU module only by NVIDIA targets, and
  external models run without a local inference runtime.

### Fixed

- Downloaded Kubernetes SSO kubeconfigs now use the appliance's current private
  control-plane IP instead of its mDNS name for the API endpoint, allowing
  OpenLens and other proxying GUI clients to connect without `.local` DNS
  support while preserving the stable Keycloak issuer.
- The bare-metal first-run code now appears on a dedicated, periodically
  refreshed virtual console after cloud-init has finished. A centered,
  color-coded appliance panel separates the access paths, claim code, TLS
  fingerprint, and next steps. Boot logs remain on the first console, internal
  CNI and virtual-interface addresses are hidden, and completion clears the
  claim from the physical display.
- OpenClaw instances now consume the generated LiteLLM provider catalog and
  start with the catalogued local model instead of silently falling back to the
  built-in public OpenAI provider.
- Hermes instance URLs now open the bundled web dashboard on port `9119`
  instead of routing browsers to the API-only gateway root on port `8443`.
- Odysseus instances now register their selected model and the shared LiteLLM
  endpoint through the Odysseus API instead of relying on unsupported
  environment variables.
- Magic Stick-managed KubeOpenCode templates now receive model-specific context
  and output limits, preventing OpenCode from requesting 32000 output tokens
  from local vLLM models with a smaller total context window.
- Enabled modules are suspended instead of destructively pruned while their
  dependencies are temporarily unready during a source or operator rollout.
- Browser-streamed responses from LiteLLM, AnythingLLM, KubeOpenCode, and all
  catalogued application instances are no longer terminated by Envoy's default
  15-second request timeout.
- LiteLLM's SSO policy no longer replaces its `Bearer sk-...` virtual-key
  header with the Keycloak access token on UI and API requests.
- The enabled LiteLLM module again exposes its generated UI and API credentials
  to authorized operators and administrators from the dashboard Services tab.
- The Envoy Gateway now redirects appliance HTTP URLs, including LiteLLM UI
  paths, to the equivalent HTTPS URL instead of refusing port 80 connections.

### Removed

- The ConfigMap-rendered HTML/JavaScript dashboard, renderer sidecar, obsolete
  UI tests, and separate preview Deployment, Service, mDNS route and SSO entries.
- Human default passwords and the generated `keycloak-local-admin` Secret from
  new installations.
- Application-specific manifest builders, cleanup lists, and direct workload
  permissions from the Magic Stick Operator.

### Security

- Dashboard user administration uses a dedicated scoped Keycloak service
  account, exact-name Kubernetes Secret RBAC, live administrator checks,
  same-origin mutation protection, and last-local-administrator safeguards.
- Human Kubernetes access uses short-lived OIDC credentials, PKCE, direct
  Keycloak group membership, least-privilege RBAC, public CA material, and no
  static bearer token or password in generated kubeconfigs.
