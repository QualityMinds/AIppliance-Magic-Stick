# Magic Stick project instructions

## Product and architecture

- Build for users and administrators without Kubernetes experience. Keep the
  normal path simple and technical detail available separately.
- `readonly-public` plus dashboard/runtime configuration is the default.
  External GitOps repositories and overlays are optional advanced integrations.
- Use trunk-based development: short-lived reviewed PRs target `main`; there is
  no regular `develop` integration/release branch. Normal fresh installations
  resolve a verified stable product release once and stay tag/SHA-bound.
  Branch-following installations are explicit development opt-ins and are never
  silently migrated. A main merge is not a stable product release.
- Coordinate immutable image pins through a normal promotion PR, never a direct
  bot push to main. Publish a new immutable product tag only after the exact
  final GitOps commit, original image builds and license evidence are qualified.
- Update CPU, NVIDIA, AMD and Intel vLLM together to one exact stable upstream
  release. Verify all images and required CI; test on available hardware and
  mark unavailable hardware untested, not passed. Do not promote a subset. See
  the [coordinated vLLM version policy](docs/development/model-integration.md#coordinated-vllm-version-policy).
- Keep `Appliance/local.spec` Git-owned. Clients use the shared API and runtime
  intent (`ModuleActivation`, `ModelActivation`, `AppInstance`, settings and
  existing host-operation APIs); controllers create the resulting workloads.
- Use existing module, application and compute-target catalogs and typed API
  contracts. Do not create parallel lists, orchestration paths or capability rules.
- Preserve `<instance-name>.<instance-type>.<domain>` for instance hostnames and
  compatibility of saved settings and existing engine/model lifecycles.
- Verify new runtime flags and hardware claims against the selected upstream
  version. A detected device or green operator is not proof of working inference.
- Treat [LICENSE](LICENSE), [LICENSING.md](LICENSING.md) and
  [third-party notices](THIRD_PARTY_NOTICES.md) as authoritative. Do not invent
  editions, entitlements or distribution approval in UI or documentation.

## Scope and public safety

- Check the working tree first; preserve unrelated changes and keep commits scoped.
- Analysis means inspect and explain. Implementation permits scoped local edits
  and checks, not an unrequested commit, push or live deployment.
- Commit/push, Pages publication, container publication and appliance rollout are
  separate outcomes. Follow the requested scope; a skill never grants authority.
  Normal CI side effects of an authorized push are not manual rollout verification.
- Live inspection is read-only unless the task authorizes remediation. Reboots,
  network/firmware changes, deleting workloads or clearing caches need authority
  covering that disruption. Do not clear operation state to force a retry.
- Never publish credentials, private keys, kubeconfigs, decoded Secrets, personal
  data or private deployment values in files, screenshots, logs or test output.
  Use `example.local`, `example.com`, `CHANGEME`, synthetic fixtures, generated
  Secrets or documented variables. Public upstream/project URLs are not secrets.
- Keep deployment-specific storage sizes, model selections and runtime seeds out
  of reusable bases. Keep `examples/demo` render-only and public-safe.
- Do not commit generated installer media, caches, build output or local access
  files. Versioned documentation images/diagrams follow their provenance rules.

## Area guidance and documentation

Read [dashboard/AGENTS.md](dashboard/AGENTS.md) for clients or shared API changes
(including API code under `magic-cluster/apps/dashboard`). Read
[docs/AGENTS.md](docs/AGENTS.md) for README, handbook, website or public collateral.
Use the smallest relevant set of skills below; detailed procedures stay in docs.

Update the matching contract when behavior changes:

| Change | Canonical sources |
|---|---|
| New user-facing feature | [Feature overview](docs/get-started/features.md), [Unreleased changelog](CHANGELOG.md#unreleased), affected user/reference guides |
| Dashboard, API, authorization | [Development](docs/development/dashboard.md), [API](docs/reference/dashboard-api.md), [user guide](docs/user-guide/dashboard.md) |
| Model configuration/lifecycle/routing | [Model integration](docs/development/model-integration.md), [controls](docs/reference/model-controls.md), [catalog](docs/reference/model-catalog.md), `docs/user-guide/models/` |
| Catalogs, controllers, CRDs, modules | [Modules](docs/reference/module-catalog.md), [resources](docs/reference/kubernetes-resources.md), [controllers](docs/concepts/controllers.md), [application controls](docs/reference/application-controls.md) |
| Host, installer, network, GPU | [Host management](docs/administration/host-management.md), [configuration](docs/reference/configuration.md), `docs/installation/`, `magic-host/README.md`, `magic-installer/README.md` |
| Flux, overlays, images | [Architecture](docs/concepts/architecture.md), [overlays](docs/development/gitops-overlays.md), [image promotion](docs/development/image-promotion.md), [notices](THIRD_PARTY_NOTICES.md) |
| Website, handbook, public project process | [Documentation](docs/development/documentation.md), [website](docs/development/website.md), root README/legal/support/governance files as affected |

Legacy root documentation pages are compatibility links, not editing targets.
Preserve old paths/anchors through `docs/migration.json`; do not duplicate guides.

## Adding services

Follow [Adding a Dashboard service](docs/development/extensions.md#adding-a-dashboard-service)
and the [GitOps/module skill](.agents/skills/magicstick-gitops-module/SKILL.md).

- A Services entry needs module catalog metadata and a reusable module base.
  A service with **New Instance** also needs an application catalog entry and an
  instance Helm chart. Keep IDs, dependencies and route targets consistent.
- Choose an operator-backed chart or a direct workload chart from verified
  upstream behavior. Reuse generic `ModuleActivation`/`AppInstance` reconciliation;
  keep new optional services disabled by default unless requested otherwise.
- Extend the existing Services form for supported application values. Trace them
  through the shared API, saved `AppInstance.spec.values` and chart schema/templates.
  Keep discovery catalog-driven and preserve CLI/TUI contracts and authorization.
- Pin usable runtime versions; use the shared model catalog and Secret references
  where needed. Preserve operator-owned SSO routes and derived hostnames. Define
  workspace persistence, update behavior and data retention on removal.
- Declare `litellmKey` in the application/module catalog for inference consumers;
  reuse the common owner-scoped key lifecycle and never mount the admin key into
  application instances. Forward known model capabilities through the shared
  catalog and verified native schemas, preserving false versus unknown.
- Verify creation, missing dependencies, status/URLs and removal at the affected
  layers. For new features, update the [feature overview](docs/get-started/features.md),
  [Unreleased changelog](CHANGELOG.md#unreleased) and matching user/reference docs.
  Update third-party notices as needed; report rendering, container checks and
  live acceptance separately.

## Regression coverage for behavior changes

- For every new or changed feature and bug fix, use the
  [regression skill](.agents/skills/magicstick-regression/SKILL.md) to review affected
  cases in the [test catalog](docs/development/regression-test-catalog.md).
  Make the coverage decision in the same change, not as an unspecified follow-up.
- Add or update focused owning-layer tests and affected regression scenarios,
  fixtures, selectors and contracts. For a bug fix, cover the failure that prompted
  it. Preserve relevant existing engines, roles, hardware variants and saved settings.
- Keep case IDs, variant/layer requirements, selection profiles and the catalog's
  implementation ledger in sync when coverage changes. A test file that is never
  selected is not implemented campaign coverage; fixtures are not live acceptance.
- If existing tests already cover the change, explain which ones and why. If a
  needed test cannot be implemented or run, state the gap; do not weaken assertions
  or hide required cases. Prose-only changes normally need no appliance regression.
- Report the regression impact and actual checks at handoff. Select proportionate
  isolated checks; do not automatically build, deploy or run a disruptive full
  campaign. Live runs remain within the task's authorized test-server scope and
  use the [current runner procedure](docs/development/regression-remaining-p0.md).

## Validation and completion

Run checks proportionate to touched behavior and broaden for shared contracts.
Commands below run from the repository root unless noted. Use the documented
environment/locked dependencies; a missing tool is a reported gap, not a pass.

| Area | Checks to select |
|---|---|
| Instructions/skills | `python tools/check_agent_guidance.py`; `python -m unittest tests.test_agent_guidance` |
| Docs/website | With `requirements-docs.txt`: `python -m unittest tests.test_docs tests.test_website`; `python tools/docs.py build`; changed site JS: `node --check docs/site.js` |
| Regression runner/scenarios | `bash tools/regression.sh typecheck`, `selftest` and affected `phaseN-fast` / `phaseN-fixtures`; rebuild the runner after source changes. Live phases / `all` only within authorized registered-lab scope |
| Dashboard clients | In `dashboard/`: `pnpm typecheck`, `pnpm test`, `pnpm build`; inspect changed UI at desktop/mobile sizes |
| Dashboard API | Relevant tests in `magic-cluster/apps/dashboard` and `dashboard/apps/api`; render `magic-cluster/apps/dashboard` if deployment/RBAC changes |
| Operator/catalog/CRDs | Relevant tests in `magic-cluster/platform/magicstick-operator/controller`; render that base and affected modules |
| Flux graph/profile | Render `magic-cluster/flux/entrypoints/base`, `magic-cluster/flux/entrypoints/single-node` and affected bases; demo composition if affected |
| Host automation | Affected role tests; `ANSIBLE_ROLES_PATH=magic-host/roles ansible-playbook --syntax-check magic-host/playbooks/local.yml` for Ansible changes |
| Installer | Shell syntax/CLI checks and relevant `tests/test_install_entrypoints.py`, `tests/test_installer_network.py`, `tests/test_installer_boot.py`, `tests/test_git_http_fallback.py` |

- Use `kubectl kustomize <base>` for a local render; it does not validate a live cluster.
- Before reporting a new user-facing feature as complete or publishing its source,
  check the feature overview, Unreleased changelog and affected user/reference
  guides listed above. Record the updated pages in the PR or handoff and explain
  any item that does not apply. Review coverage separately from link/build checks.
- Run `git diff --check`; scan public changes with
  `gitleaks detect --source . --config .gitleaks.toml --no-git --redact` before publishing.
- Use the `regression-image` job in
  [.github/workflows/regression-runner.yml](.github/workflows/regression-runner.yml)
  to verify Docker regression-runner builds and isolated container checks.
  Do not repeat image builds in the local agent workspace unless requested.
  After an authorized push, check the CI result for that exact commit; a started
  job or an unrelated image build is not a passing runner-build result.
- Select applicable sections of the [release checklist](docs/development/release-checklist.md).
  Full distribution acceptance is not required for an unrelated documentation edit.
  Keep normal license review advisory; strict distribution review is explicit.
  Secret, source-consistency and relevant runtime failures remain errors.
- Report local checks, skipped/unavailable checks, source publication, image build,
  digest promotion and live acceptance separately. CI started is not CI passed.
  A source push is not a rollout; an offline appliance is not verified deployed.

## Repository skills

Skills live in `.agents/skills/`, without duplicate copies in `.codex/skills/`:

- [Dashboard/runtime](.agents/skills/magicstick-dashboard-runtime/SKILL.md)
- [GitOps/modules](.agents/skills/magicstick-gitops-module/SKILL.md)
- [Host/hardware](.agents/skills/magicstick-host-hardware/SKILL.md)
- [Regression coverage/tests](.agents/skills/magicstick-regression/SKILL.md)
- [Documentation/website](.agents/skills/magicstick-docs-website/SKILL.md)
- [Publication/rollout](.agents/skills/magicstick-publish-rollout/SKILL.md)
- [Versioned releases](.agents/skills/magicstick-release/SKILL.md)

General safety and ownership rules belong here, not in a catch-all maintenance
skill. Keep each skill concise, link canonical procedures, and validate its
metadata/references plus realistic task boundaries after changing it.
