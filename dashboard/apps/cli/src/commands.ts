import {promises as fs} from 'node:fs';
import {canAdminister, consoleAccessLabel, flattenInstances, formatBytes, formatMi, gpuCompatibilityParameters, gpuValidationSummary, openCodeToolFields, openCodeToolModeLabels, titleFromKey} from '@magicstick/dashboard-core';
import {ApiError, type MagicStickApi} from '@magicstick/dashboard-api-client';
import {parseArguments, option, optionValues, type ParsedArguments} from './args';
import {phase, stringify, table, truncate} from './output';
import {createRuntime, type Runtime, type RuntimeOptions, type SessionKind} from './runtime';
import {ConsoleSignInUnavailableError, LoginCancelledError} from './auth';
import {loadSnapshot} from './snapshot';
import {runTui} from './tui';
import {createDemoRuntime} from './demo';
import {licenseLines, previewLines, readLicenseFile, saveLicenseFile} from './license';
import {CONSOLE_ACCESS_LEVELS, OPEN_CODE_PERMISSION_MODES, type ConsoleAccessLevel, type InstanceSharing, type OpenCodePermissionMode} from '@magicstick/dashboard-contracts';

export const VERSION = '0.1.0';

export interface CliIo {
  stdout: (value: string) => void;
  stderr: (value: string) => void;
  readStdin: () => Promise<string>;
}

export interface CliDependencies {
  createRuntime?: (options?: RuntimeOptions) => Promise<Runtime>;
  runTui?: typeof runTui;
  /** Calls `cancel` when the person at the terminal presses Esc; returns a disposer. */
  cancelOnKey?: (cancel: () => void) => () => void;
}

const cancelOnTerminalKey = (cancel: () => void) => {
  const input = process.stdin;
  if (!input.isTTY) return () => undefined;
  const onData = (data: Buffer) => {
    if (['\u001b', 'q', '\u0003'].includes(data.toString('utf8'))) cancel();
  };
  input.setRawMode(true);
  input.resume();
  input.on('data', onData);
  return () => {
    input.off('data', onData);
    input.setRawMode(false);
    input.pause();
  };
};

const defaultIo: CliIo = {
  stdout: (value) => process.stdout.write(value),
  stderr: (value) => process.stderr.write(value),
  readStdin: async () => {
    const chunks: Buffer[] = [];
    for await (const chunk of process.stdin) chunks.push(Buffer.from(chunk));
    return Buffer.concat(chunks).toString('utf8');
  },
};

const HELP = `Magic Stick CLI and TUI

Usage:
  magicstick [global options] <command>
  magicstick tui
  magicstick tui --demo
  magicstick console

Interactive TUI:
  A seven-line space banner shows the branded USB spacecraft powering up a PC.
  The stick docks once and stays connected; decorative visitors appear rarely.
  The PC's status, usage %, and TPS (tokens/sec) are artificial, not live data.
  Animation runs continuously, including in dialogs; short terminals hide it.
  Browse with arrow keys or h/j/k/l. Operators can enable/disable services and
  create/remove models. Administrators can additionally manage users, named API
  keys, offline licenses, and SSO-backed Kubernetes access. Forms and confirmations
  use the same authenticated control API as the commands below.
  console is the appliance-monitor mode. On the appliance's own monitor it is
  signed in automatically with the access level an administrator configured
  (console-access), so it also works without a network or a second device.
  Press x to act as a different user; a device-flow login is requested only
  for that, or when automatic console sign-in is switched off.
  tui --demo previews all pages with synthetic, read-only data, without a backend
  or login. No saved configuration or credentials are accessed.

Authentication:
  login [--no-open]                    Sign in with the Keycloak device flow
  logout                               Delete the locally cached session
  whoami                               Show the current identity and role

Read commands:
  overview                             Appliance, module, instance and model summary
  service list                         List modules
  hardware list                        GPU profiles, nodes and optional engine validation
  instance list                        List application instances
  instance access <name>                Show instance sharing policy (admin)
  instance permissions <name>           Show OpenCode workspace tool permissions
  instance principals [--kind users|groups] [--search text]
  model list                           List models and compute targets
  model search <query> [--provider huggingface|ollama]
  model popular [--provider huggingface|ollama]
  model artifacts <repo> [--provider huggingface|ollama]
  settings get
  console-access get                   Automatic sign-in of the appliance monitor (admin)
  user list [--search text] [--first 0] [--max 25]
  api-key list
  kubernetes-access list [--search text]
  status                               Hardware and Kubernetes status
  license status                       Offline license and capability status (admin)
  license inspect <file>               Validate without replacing the active license
  license export <file>                Save the active license; never overwrite a file

Mutation commands:
  service enable <name> [--set key=value ...]
  service disable <name>
  service credentials <name>
  hardware profile <id|upstream> [--allow-experimental]
  hardware validate --yes               Request bounded GPU validation jobs
  instance create <type> --file payload.json
  instance remove <name>
  instance credentials <name>
  instance share <name> --file policy.json --yes
  instance permissions <name> [--inspect allow|ask|deny] [--edit allow|ask|deny] --yes
  instance permission-managers <name> --file managers.json --yes
  model estimate --file payload.json
  model create-local --file payload.json
  model create-external --file payload.json
  model remove <name>
  model cleanup-runtime
  settings set [--public-domain domain] [--mdns-domain domain]
  console-access set <off|viewer|operator|admin>
  user create <username> --password-file file [--access-level user|viewer|operator|admin]
  user update <id> [--first-name value] [--last-name value] [--email value]
  user role <id> <user|viewer|operator|admin>
  user enable|disable <id>
  user password <id> --password-file file [--permanent]
  user delete <id> --confirm <username>
  api-key create <name>
  api-key revoke <id>
  kubernetes-access set <id> <none|viewer|operator|admin>
  kubernetes-access kubeconfig <id> [--output path|-]
  license import <file> --yes           Validate and atomically replace license (admin)

Global options:
  --api-url URL        Default: https://api.magicstick.local
  --issuer URL         Default: derived id.<domain>/realms/magicstick
  --client-id ID       Default: magicstick-cli
  --ca-file PATH       Trust this public appliance CA; saved after login
  --json               Machine-readable JSON output
  --no-color           Disable ANSI colors in the TUI
  --refresh SECONDS    TUI refresh interval; minimum 5, default 15
  --demo              Offline read-only preview (tui only)
  -h, --help           Show this help
  -V, --version        Show the CLI version

Environment:
  MAGICSTICK_API_URL, MAGICSTICK_ISSUER, MAGICSTICK_CLIENT_ID, MAGICSTICK_CA_FILE
  MAGICSTICK_ACCESS_TOKEN (non-persistent automation token)
  MAGICSTICK_CONFIG_HOME, NODE_EXTRA_CA_CERTS
`;

const textOption = (parsed: ParsedArguments, name: string) => {
  const value = option(parsed, name);
  return typeof value === 'string' ? value : undefined;
};

const integerOption = (parsed: ParsedArguments, name: string, fallback: number) => {
  const raw = textOption(parsed, name);
  if (raw === undefined) return fallback;
  const value = Number(raw);
  if (!Number.isInteger(value) || value < 0) throw new Error(`--${name} must be a non-negative integer.`);
  return value;
};

const required = (value: string | undefined, description: string) => {
  if (!value) throw new Error(`Missing ${description}. Run \`magicstick --help\` for usage.`);
  return value;
};

const readJsonPayload = async (parsed: ParsedArguments, io: CliIo) => {
  const filename = required(textOption(parsed, 'file'), '--file');
  const content = filename === '-' ? await io.readStdin() : await fs.readFile(filename, 'utf8');
  try { return JSON.parse(content) as unknown; } catch { throw new Error(`The payload in ${filename} is not valid JSON.`); }
};

const readPassword = async (parsed: ParsedArguments, io: CliIo) => {
  const filename = textOption(parsed, 'password-file');
  if (filename) return (filename === '-' ? await io.readStdin() : await fs.readFile(filename, 'utf8')).replace(/[\r\n]+$/, '');
  if (option(parsed, 'password-stdin')) return (await io.readStdin()).replace(/[\r\n]+$/, '');
  throw new Error('Use --password-file <path|-> or --password-stdin; passwords are intentionally not accepted as command-line values.');
};

const output = (io: CliIo, parsed: ParsedArguments, value: unknown, human: () => string) => {
  io.stdout(option(parsed, 'json') ? stringify(value) : `${human()}\n`);
};

export const consoleLoginRequired = (error: unknown, kind: SessionKind = 'none') => {
  if (error instanceof ApiError && error.status === 401) return true;
  // An administrator switched automatic console sign-in off: the console
  // identity still authenticates but no longer holds any dashboard role.
  if (kind === 'console' && error instanceof ApiError && error.status === 403) return true;
  const messages: string[] = [];
  let current: unknown = error;
  for (let depth = 0; depth < 6 && current && typeof current === 'object'; depth += 1) {
    if (current instanceof ConsoleSignInUnavailableError) return true;
    messages.push(current instanceof Error ? current.message : String(current));
    current = (current as {cause?: unknown}).cause;
  }
  return /not signed in|saved login has expired|invalid or expired access token|invalid_grant|token is not active|session not active|refresh token/i.test(messages.join(' '));
};

const consoleLoginScreen = ({verificationUri, userCode}: {verificationUri: string; userCode: string}, cancellable = false) => [
  '\x1b[2J\x1b[H',
  '============================================================',
  '                         MAGIC STICK',
  '============================================================',
  '',
  'Anmeldung fuer die lokale Bedienoberflaeche',
  '',
  '1. Oeffne diese Adresse auf einem Geraet im lokalen Netzwerk:',
  `   ${verificationUri}`,
  '',
  '2. Gib dort diesen einmaligen Code ein:',
  '',
  `                         ${userCode}`,
  '',
  'Die TUI startet automatisch nach erfolgreicher Anmeldung.',
  'Es wird kein Passwort auf dem Magic Stick gespeichert.',
  ...(cancellable ? ['', 'Esc: abbrechen und zur bisherigen Sitzung zurueckkehren'] : []),
  '',
].join('\n');

/**
 * Makes sure the appliance console has a working session. The automatic
 * console session is preferred; the device login is the fallback when it is
 * switched off or unavailable, and the explicit path for switching users.
 */
const ensureConsoleSession = async (runtime: Runtime, io: CliIo, dependencies: CliDependencies, switchUser: boolean): Promise<void> => {
  const usableSession = async () => {
    for (;;) {
      try {
        await runtime.api.session();
        return true;
      } catch (error) {
        const kind = runtime.sessionKind();
        if (!consoleLoginRequired(error, kind)) throw error;
        if (kind !== 'user') return false;
        // A stale saved login must not hide the automatic console session.
        await runtime.logout();
        if (runtime.sessionKind() !== 'console') return false;
      }
    }
  };
  if (!switchUser && await usableSession()) return;

  const controller = new AbortController();
  const release = switchUser ? (dependencies.cancelOnKey ?? cancelOnTerminalKey)(() => controller.abort()) : () => undefined;
  try {
    await runtime.login(false, (details) => io.stdout(consoleLoginScreen(details, switchUser)), controller.signal);
  } catch (error) {
    // Switching users is optional: keep the working session when it fails.
    if (!switchUser) throw error;
    io.stdout(error instanceof LoginCancelledError
      ? '\nAnmeldung abgebrochen.\n'
      : `\nAnmeldung nicht moeglich: ${error instanceof Error ? error.message : String(error)}\n`);
    return ensureConsoleSession(runtime, io, dependencies, false);
  } finally {
    release();
  }
  const session = await runtime.api.session();
  io.stdout(`\nAngemeldet als ${session.username}. TUI wird geladen ...\n`);
};

const consoleAccessCommand = async (runtime: Runtime, parsed: ParsedArguments, io: CliIo, action: string, level?: string) => {
  const describe = (result: {available: boolean; accessLevel: ConsoleAccessLevel}) => result.available
    ? `Automatic console sign-in: ${consoleAccessLabel(result.accessLevel)}`
    : 'Automatic console sign-in is not provisioned on this appliance yet.';
  if (!action || action === 'get') {
    const result = await runtime.api.consoleAccess();
    output(io, parsed, result, () => describe(result));
    return;
  }
  if (action !== 'set') throw new Error(`Unknown console-access action: ${action}`);
  if (!CONSOLE_ACCESS_LEVELS.includes(level as ConsoleAccessLevel)) throw new Error('Usage: magicstick console-access set <off|viewer|operator|admin>');
  const result = await runtime.api.updateConsoleAccess(level as ConsoleAccessLevel);
  output(io, parsed, result, () => describe(result));
};

const summary = async (api: MagicStickApi, parsed: ParsedArguments, io: CliIo) => {
  const snapshot = await loadSnapshot(api);
  const modules = Object.values(snapshot.modules.modules ?? {});
  const instances = flattenInstances(snapshot.instances);
  const value = {
    appliance: {name: snapshot.appliance.metadata?.name ?? 'local', phase: snapshot.appliance.status?.phase},
    modules: {enabled: modules.filter((item) => item.enabled).length, total: modules.length},
    instances: instances.length,
    models: snapshot.models.activations.length,
    loadedAt: new Date(snapshot.loadedAt).toISOString(),
  };
  output(io, parsed, value, () => table(['RESOURCE', 'VALUE', 'STATUS'], [
    ['Appliance', value.appliance.name, phase(value.appliance.phase)],
    ['Modules', `${value.modules.enabled}/${value.modules.total}`, 'enabled'],
    ['Instances', value.instances, 'configured'],
    ['Models', value.models, 'activated'],
  ]));
};

const serviceCommand = async (runtime: Runtime, parsed: ParsedArguments, io: CliIo, action: string, name?: string) => {
  if (!action || action === 'list') {
    const payload = await runtime.api.modules();
    const catalog = payload.catalogJson?.modules ?? {};
    output(io, parsed, payload, () => table(['NAME', 'DISPLAY NAME', 'ENABLED', 'PHASE'], Object.entries(payload.modules ?? {}).map(([id, item]) => [
      id, item.displayName ?? catalog[id]?.displayName ?? titleFromKey(id), item.enabled ? 'yes' : 'no', phase(item.status?.phase),
    ])));
    return;
  }
  const id = required(name, 'service name');
  if (action === 'enable') {
    const parameters = Object.fromEntries(optionValues(parsed, 'set').map((entry) => {
      const separator = entry.indexOf('=');
      if (separator < 1) throw new Error(`Invalid --set ${entry}; expected key=value.`);
      return [entry.slice(0, separator), entry.slice(separator + 1)];
    }));
    const result = await runtime.api.enableModule(id, parameters);
    output(io, parsed, result, () => `Enabled ${id}.`);
    return;
  }
  if (action === 'disable') {
    const result = await runtime.api.disableModule(id);
    output(io, parsed, result, () => `Disabled ${id}.`);
    return;
  }
  if (action === 'credentials') {
    const result = await runtime.api.moduleCredentials(id);
    output(io, parsed, result, () => table(['KEY', 'VALUE'], (result.credentials ?? []).map((item) => [item.key, item.value])));
    return;
  }
  throw new Error(`Unknown service action: ${action}`);
};

const hardwareCommand = async (runtime: Runtime, parsed: ParsedArguments, io: CliIo, action: string, name?: string) => {
  const status = await runtime.api.status();
  const compatibility = status.hardwareOperators?.['amd-gpu']?.compatibility;
  if (!action || action === 'list') {
    output(io, parsed, status.hardwareOperators ?? {}, () => [
      table(['OPERATOR', 'PHASE', 'RESOURCES'], Object.entries(status.hardwareOperators ?? {}).map(([id, item]) => [id, item.phase, item.allocatableResources ?? 0])),
      '', `AMD profile: ${compatibility?.selectedProfile || 'upstream rules'}`,
      'Engine validation is optional. GPU availability and runtime adoption are separate from test results.',
      table(['PROFILE', 'VERSION', 'EXPERIMENTAL', 'MEMORY'], (compatibility?.profiles ?? []).map((item) => [item.id, item.version, item.experimental ? 'yes' : 'no', item.memoryArchitecture])),
      '', table(['NODE', 'PROFILE', 'DRIVER', 'GPU RESOURCE', 'OLLAMA', 'VLLM'], (compatibility?.nodes ?? []).map((node) => [node.node, node.profileId || 'upstream', node.hostDriverReady === true ? 'ready' : 'not verified', node.resourceRegistered === true ? 'registered' : 'not verified', gpuValidationSummary(node.validation?.OLlama), gpuValidationSummary(node.validation?.VLLM)])),
      ...(compatibility?.nodes ?? []).flatMap((node) => Object.entries(node.validation ?? {}).filter(([, validation]) => validation.runtimeMessage).map(([engine, validation]) => `${node.node} ${engine}: ${validation.runtimeMessage}`)),
      ...(compatibility?.nodes ?? []).filter((node) => node.memoryArchitecture === 'unified').map((node) => `${node.node}: installed RAM ${formatMi(node.installedMemoryMi)}; fixed GPU reservation ${formatMi(node.firmwareReservedMi)}; OS-visible shared RAM ${formatMi(node.physicalMemoryMi)}; dynamic GPU ceiling ${formatMi(node.gpuAccessibleMi)} (within Linux RAM, not extra). One GPU: driver capacity ${formatMi(node.gpuCapacityMi)}; allocation ${node.gpuAllocationMode ?? 'unknown'}; source ${node.gpuCapacitySource ?? 'unavailable'}. Firmware and dynamic limits are not added. Dynamic memory is not a protected reservation. Accounting ${node.memoryAccountingVerified ? 'verified' : 'not verified'}.`),
    ].join('\n'));
    return;
  }
  if (!canAdminister(await runtime.api.session())) throw new Error('Administrator access is required to change GPU profiles or run validation.');
  if (!compatibility) throw new Error('The server has not reported its GPU compatibility catalog.');
  if (action === 'profile') {
    const id = required(name, 'profile id or upstream');
    const parameters = gpuCompatibilityParameters(id === 'upstream' ? '' : id, compatibility.profiles, option(parsed, 'allow-experimental') === true);
    const result = await runtime.api.enableModule('amd-gpu', parameters);
    output(io, parsed, result, () => `Saved GPU compatibility profile ${id} without starting engine tests. Run hardware list to inspect host and GPU resource readiness; engine validation is optional.`);
    return;
  }
  if (action === 'validate') {
    if (option(parsed, 'yes') !== true) throw new Error('GPU validation downloads test images and uses GPU resources. Repeat with --yes to confirm.');
    if (!compatibility.selectedProfile) throw new Error('Select a compatibility profile before requesting validation.');
    const parameters = gpuCompatibilityParameters(compatibility.selectedProfile, compatibility.profiles, compatibility.allowExperimental === true);
    parameters.validationRequest = `cli-${Date.now()}-${crypto.randomUUID()}`;
    const result = await runtime.api.enableModule('amd-gpu', parameters);
    output(io, parsed, result, () => 'GPU validation requested. Engines are evaluated separately; inspect hardware list for results.');
    return;
  }
  throw new Error(`Unknown hardware action: ${action}`);
};

const licenseCommand = async (runtime: Runtime, parsed: ParsedArguments, io: CliIo, action: string, filename?: string) => {
  if (!action || action === 'status') {
    const status = await runtime.api.licenseStatus();
    output(io, parsed, status, () => licenseLines(status).join('\n'));
    return;
  }
  if (action === 'export') {
    const result = await runtime.api.exportLicense();
    await saveLicenseFile(required(filename, 'output filename'), result.content);
    io.stdout('License exported with private file permissions.\n');
    return;
  }
  if (!['inspect', 'import'].includes(action)) throw new Error(`Unknown license action: ${action}`);
  const document = await readLicenseFile(required(filename, 'license filename'));
  const preview = await runtime.api.inspectLicense(document);
  if (action === 'inspect') { output(io, parsed, preview, () => previewLines(preview).join('\n')); return; }
  if (!preview.candidate.valid) throw new Error(preview.candidate.message);
  if (option(parsed, 'yes') !== true) throw new Error('Review with `license inspect <file>`, then use `license import <file> --yes` to replace the active license.');
  const status = await runtime.api.importLicense(document, preview.current.revision);
  output(io, parsed, status, () => ['License saved.', ...licenseLines(status)].join('\n'));
};

const instanceCommand = async (runtime: Runtime, parsed: ParsedArguments, io: CliIo, action: string, name?: string) => {
  if (action === 'principals') {
    const kind = textOption(parsed, 'kind') ?? 'users';
    if (kind !== 'users' && kind !== 'groups') throw new Error('Use --kind users or groups.');
    const result = await runtime.api.instancePrincipals(kind, textOption(parsed, 'search') ?? '', integerOption(parsed, 'first', 0));
    output(io, parsed, result, () => table(['ID', 'NAME'], result.items.map((item) => [item.id, item.name])));
    return;
  }
  if (!action || action === 'list') {
    const payload = await runtime.api.instances();
    output(io, parsed, payload, () => table(['TYPE', 'NAME', 'PHASE', 'MESSAGE'], flattenInstances(payload).map((item) => [
      item.type, item.name, phase(item.value.status?.phase), truncate(item.value.status?.message),
    ])));
    return;
  }
  const id = required(name, action === 'create' ? 'instance type' : 'instance name');
  if (action === 'create') {
    const result = await runtime.api.createInstance(id, await readJsonPayload(parsed, io));
    output(io, parsed, result, () => `Created ${id} instance request.`);
  } else if (action === 'access') {
    const result = await runtime.api.instanceAccess(id);
    output(io, parsed, result, () => stringify(result));
  } else if (action === 'permissions') {
    const state = await runtime.api.openCodeToolPermissions(id);
    const permissions = {...state.permissions};
    let update = false;
    for (const {id: tool} of openCodeToolFields) {
      const mode = option(parsed, tool);
      if (mode === undefined) continue;
      if (!OPEN_CODE_PERMISSION_MODES.includes(mode as OpenCodePermissionMode)) throw new Error(`Use --${tool} allow, ask or deny.`);
      permissions[tool] = mode as OpenCodePermissionMode;
      update = true;
    }
    if (!update) {
      output(io, parsed, state, () => [
        state.managed ? 'Managed OpenCode tool permissions' : 'Native OpenCode defaults are active. Proposed initial rules:',
        ...openCodeToolFields.map(({id: tool, label}) => `${label}: ${openCodeToolModeLabels[permissions[tool]]}`),
        state.canEdit ? 'Your account can change these rules.' : 'Only a delegated workspace manager can change these rules.',
        ...(state.canDelegate ? [`Workspace managers: ${state.eligibleManagers.filter((user) => state.managers.includes(user.id)).map((user) => user.name).join(', ') || 'none'}`] : []),
      ].join('\n'));
      return;
    }
    if (option(parsed, 'yes') !== true) throw new Error('Review the workspace tool rules and use --yes to save the change.');
    const result = await runtime.api.updateOpenCodeToolPermissions(id, {uid: state.uid, expectedRevision: state.revision, permissions});
    output(io, parsed, result, () => `Tool permissions saved for ${id}. A running OpenCode instance applies them when it restarts.`);
  } else if (action === 'permission-managers') {
    if (option(parsed, 'yes') !== true) throw new Error('Review the workspace managers and use --yes to save the change.');
    const raw = await readJsonPayload(parsed, io);
    const payload = raw && typeof raw === 'object' && !Array.isArray(raw) ? raw as Record<string, unknown> : {};
    if (Object.keys(payload).length !== 1 || !Array.isArray(payload.managers) || payload.managers.some((id: unknown) => typeof id !== 'string')) {
      throw new Error('Provide a managers array containing shared-user IDs.');
    }
    const state = await runtime.api.openCodeToolPermissions(id);
    const result = await runtime.api.updateOpenCodeToolPermissions(id, {uid: state.uid, expectedRevision: state.revision, managers: payload.managers as string[]});
    output(io, parsed, result, () => `Updated the workspace managers for ${id}.`);
  } else if (action === 'share') {
    if (option(parsed, 'yes') !== true) throw new Error('Review the instance access policy and use --yes to confirm the change.');
    const policy = await readJsonPayload(parsed, io) as unknown as InstanceSharing;
    const current = await runtime.api.instanceAccess(id);
    const result = await runtime.api.updateInstanceAccess(id, policy, current.revision);
    output(io, parsed, result, () => `Updated instance sharing for ${id}.`);
  } else if (action === 'remove') {
    const result = await runtime.api.removeInstance(id);
    output(io, parsed, result, () => `Removed instance ${id}.`);
  } else if (action === 'credentials') {
    const result = await runtime.api.instanceCredentials(id);
    output(io, parsed, result, () => table(['KEY', 'VALUE'], (result.credentials ?? []).map((item) => [item.key, item.value])));
  } else throw new Error(`Unknown instance action: ${action}`);
};

const discoveryParams = (parsed: ParsedArguments, query?: string) => {
  const params = new URLSearchParams({provider: textOption(parsed, 'provider') ?? 'huggingface'});
  if (query) params.set('q', query);
  const limit = textOption(parsed, 'limit');
  const cursor = textOption(parsed, 'cursor');
  if (limit) params.set('limit', limit);
  if (cursor) params.set('cursor', cursor);
  return params;
};

const modelCommand = async (runtime: Runtime, parsed: ParsedArguments, io: CliIo, action: string, argument?: string) => {
  if (!action || action === 'list') {
    const payload = await runtime.api.models();
    output(io, parsed, payload, () => [
      table(['NAME', 'TYPE', 'PHASE', 'ENGINE', 'TARGET', 'KV CACHE'], payload.activations.map((item) => {
        const local = item.spec?.local ?? {};
        const cache = item.status?.effectiveKvCacheType
          ? String(item.status.effectiveKvCacheType)
          : item.status?.requestedKvCacheType ? `${String(item.status.requestedKvCacheType)} (pending)` : String(local.kvCacheType ?? '');
        return [item.metadata?.name, item.spec?.type, phase(item.status?.phase), String(local.engine ?? ''), String(local.computeTarget ?? ''), cache];
      })),
      '', 'Compute targets',
      table(['ID', 'AVAILABLE', 'ENGINES', 'MESSAGE'], payload.computeTargets.targets.map((target) => [target.id, target.available ? 'yes' : 'no', target.engines?.join(','), truncate(target.message)])),
    ].join('\n'));
    return;
  }
  if (action === 'search') {
    const result = await runtime.api.searchModels(discoveryParams(parsed, required(argument, 'search query')));
    output(io, parsed, result, () => table(['REPOSITORY', 'FORMAT', 'QUANTIZATION', 'SIZE'], result.results.map((item) => [item.repo, item.format, item.quantization?.label, item.sizeLabel])));
  } else if (action === 'popular') {
    const result = await runtime.api.popularModels(discoveryParams(parsed));
    output(io, parsed, result, () => table(['REPOSITORY', 'PUBLISHER', 'FORMAT', 'SIZE'], result.results.map((item) => [item.repo, item.author, item.format, item.sizeLabel])));
  } else if (action === 'artifacts') {
    const params = discoveryParams(parsed);
    params.set('repo', required(argument, 'model repository'));
    const result = await runtime.api.modelArtifacts(params);
    output(io, parsed, result, () => table(['ARTIFACT', 'FORMAT', 'QUANTIZATION', 'SIZE'], result.artifacts.map((item) => [item.repo, item.format, item.quantization?.label, item.sizeLabel])));
  } else if (action === 'estimate') {
    const result = await runtime.api.estimateMemory(await readJsonPayload(parsed, io));
    output(io, parsed, result, () => table(['MINIMUM', 'RECOMMENDED', 'WEIGHTS', 'KV CACHE', 'KV FORMAT', 'KV SAVING', 'DOWNLOAD'], [[
      formatMi(result.minimumMi), formatMi(result.recommendedMi), formatMi(result.weightsMi), formatMi(result.kvCacheMi),
      String(result.kvCacheType ?? 'default'), formatMi(result.kvCacheSavingsMi), formatBytes(result.downloadBytes),
    ]]));
  } else if (action === 'create-local' || action === 'create-external') {
    const payload = await readJsonPayload(parsed, io);
    const result = action === 'create-local' ? await runtime.api.createLocalModel(payload) : await runtime.api.createExternalModel(payload);
    output(io, parsed, result, () => `Created ${action === 'create-local' ? 'local' : 'external'} model request.`);
  } else if (action === 'remove') {
    const name = required(argument, 'model name');
    const result = await runtime.api.removeModel(name);
    output(io, parsed, result, () => `Removed model ${name}.`);
  } else if (action === 'cleanup-runtime') {
    const result = await runtime.api.removeLocalRuntime();
    output(io, parsed, result, () => 'Requested local runtime cleanup.');
  } else throw new Error(`Unknown model action: ${action}`);
};

const settingsCommand = async (runtime: Runtime, parsed: ParsedArguments, io: CliIo, action: string) => {
  if (!action || action === 'get') {
    const result = await runtime.api.settings();
    output(io, parsed, result, () => table(['PUBLIC DOMAIN', 'DASHBOARD HOST', 'MDNS DOMAIN'], [[result.publicDomain, result.dashboardHost, result.mdnsDomain]]));
    return;
  }
  if (action !== 'set') throw new Error(`Unknown settings action: ${action}`);
  const current = await runtime.api.settings();
  const result = await runtime.api.updateSettings({
    publicDomain: textOption(parsed, 'public-domain') ?? current.publicDomain,
    mdnsDomain: textOption(parsed, 'mdns-domain') ?? current.mdnsDomain,
  });
  output(io, parsed, result, () => 'Settings updated.');
};

const userCommand = async (runtime: Runtime, parsed: ParsedArguments, io: CliIo, action: string, id?: string, value?: string) => {
  if (!action || action === 'list') {
    const result = await runtime.api.users(textOption(parsed, 'search') ?? '', integerOption(parsed, 'first', 0), integerOption(parsed, 'max', 25));
    output(io, parsed, result, () => table(['ID', 'USERNAME', 'ENABLED', 'ACCESS', 'PROVIDER'], result.users.map((user) => [
      user.id, user.username, user.enabled ? 'yes' : 'no', user.effectiveAccessLevel ?? user.accessLevel, typeof user.provider === 'string' ? user.provider : String(user.source ?? ''),
    ])));
    return;
  }
  const userId = required(id, action === 'create' ? 'username' : 'user id');
  let result: unknown;
  if (action === 'create') result = await runtime.api.createUser({
    username: userId,
    password: await readPassword(parsed, io),
    accessLevel: textOption(parsed, 'access-level') ?? 'user',
    firstName: textOption(parsed, 'first-name') ?? '',
    lastName: textOption(parsed, 'last-name') ?? '',
    email: textOption(parsed, 'email') ?? '',
  });
  else if (action === 'update') result = await runtime.api.updateUser(userId, {
    ...(textOption(parsed, 'first-name') !== undefined ? {firstName: textOption(parsed, 'first-name')} : {}),
    ...(textOption(parsed, 'last-name') !== undefined ? {lastName: textOption(parsed, 'last-name')} : {}),
    ...(textOption(parsed, 'email') !== undefined ? {email: textOption(parsed, 'email')} : {}),
  });
  else if (action === 'role') result = await runtime.api.updateUserRoles(userId, required(value, 'access level'));
  else if (action === 'enable' || action === 'disable') result = await runtime.api.setUserEnabled(userId, action === 'enable');
  else if (action === 'password') result = await runtime.api.resetUserPassword(userId, await readPassword(parsed, io), !option(parsed, 'permanent'));
  else if (action === 'delete') result = await runtime.api.deleteUser(userId, required(textOption(parsed, 'confirm'), '--confirm username'));
  else throw new Error(`Unknown user action: ${action}`);
  output(io, parsed, result, () => `User ${action} completed.`);
};

const apiKeyCommand = async (runtime: Runtime, parsed: ParsedArguments, io: CliIo, action: string, argument?: string) => {
  if (!action || action === 'list') {
    const result = await runtime.api.apiAccess();
    output(io, parsed, result, () => table(['ID', 'NAME', 'HINT', 'STATUS'], result.items.map((item) => [item.id, item.name, item.keyHint, item.status])));
  } else if (action === 'create') {
    const result = await runtime.api.createApiKey(required(argument, 'API key name'));
    output(io, parsed, result, () => `API key created. Copy it now; it is shown only once:\n${result.key}`);
  } else if (action === 'revoke') {
    const id = required(argument, 'API key id');
    const result = await runtime.api.revokeApiKey(id);
    output(io, parsed, result, () => `Revoked API key ${id}.`);
  } else throw new Error(`Unknown api-key action: ${action}`);
};

const kubernetesCommand = async (runtime: Runtime, parsed: ParsedArguments, io: CliIo, action: string, id?: string, level?: string) => {
  if (!action || action === 'list') {
    const result = await runtime.api.kubernetesAccess(textOption(parsed, 'search') ?? '', integerOption(parsed, 'first', 0), integerOption(parsed, 'max', 100));
    output(io, parsed, result, () => table(['ID', 'USERNAME', 'ENABLED', 'ACCESS'], result.users.map((user) => [user.id, user.username, user.enabled ? 'yes' : 'no', user.accessLevel ?? 'none'])));
  } else if (action === 'set') {
    const result = await runtime.api.updateKubernetesAccess(required(id, 'user id'), required(level, 'access level'));
    output(io, parsed, result, () => 'Kubernetes access updated.');
  } else if (action === 'kubeconfig') {
    const result = await runtime.api.kubeconfig(required(id, 'user id'));
    const filename = textOption(parsed, 'output');
    if (!filename || filename === '-') io.stdout(result.content.endsWith('\n') ? result.content : `${result.content}\n`);
    else {
      await fs.writeFile(filename, result.content, {mode: 0o600});
      io.stdout(`Wrote ${filename}.\n`);
    }
  } else throw new Error(`Unknown kubernetes-access action: ${action}`);
};

const statusCommand = async (runtime: Runtime, parsed: ParsedArguments, io: CliIo) => {
  const result = await runtime.api.status();
  output(io, parsed, result, () => [
    table(['OPERATOR', 'ACTIVE', 'PHASE', 'MESSAGE'], Object.entries(result.hardwareOperators ?? {}).map(([id, item]) => [id, item.operatorActive ? 'yes' : 'no', phase(item.phase), truncate(item.message)])),
    '', table(['RESOURCE', 'COUNT'], [['Flux', result.fluxKustomizations?.length], ['Pods', result.pods?.length], ['Services', result.services?.length], ['Ingresses', result.ingresses?.length], ['HTTPRoutes', result.httpRoutes?.length]]),
  ].join('\n'));
};

export const runCli = async (argv: string[], suppliedIo: Partial<CliIo> = {}, dependencies: CliDependencies = {}) => {
  const io = {...defaultIo, ...suppliedIo};
  const parsed = parseArguments(argv);
  if (option(parsed, 'version')) {
    io.stdout(`${VERSION}\n`);
    return 0;
  }
  if (option(parsed, 'help') || !parsed.positionals.length) {
    io.stdout(HELP);
    return 0;
  }
  const [command = '', action = '', argument, extra] = parsed.positionals;
  if (option(parsed, 'demo')) {
    if (command !== 'tui' || parsed.positionals.length !== 1) throw new Error('Offline preview is available only with `magicstick tui --demo`.');
    await (dependencies.runTui ?? runTui)(createDemoRuntime(), {
      demo: true,
      color: !option(parsed, 'no-color'),
      refreshSeconds: integerOption(parsed, 'refresh', 15),
    });
    return 0;
  }
  const runtimeFactory = dependencies.createRuntime ?? createRuntime;
  if (option(parsed, 'insecure') !== undefined) {
    throw new Error('--insecure is no longer supported. Trust the appliance CA with --ca-file or MAGICSTICK_CA_FILE.');
  }
  const runtime = await runtimeFactory({
    apiUrl: textOption(parsed, 'api-url'), issuer: textOption(parsed, 'issuer'), clientId: textOption(parsed, 'client-id'),
    caFile: textOption(parsed, 'ca-file'),
  });
  if (command === 'login') {
    await runtime.login(!option(parsed, 'no-open'), ({verificationUri, userCode, completeUri}) => {
      io.stdout(`Open ${completeUri ?? verificationUri}\nEnter code: ${userCode}\nWaiting for authentication…\n`);
    });
    const session = await runtime.api.session();
    output(io, parsed, session, () => `Signed in as ${session.username}.`);
  } else if (command === 'logout') {
    await runtime.logout();
    io.stdout('Signed out locally.\n');
  } else if (command === 'whoami') {
    const result = await runtime.api.session();
    output(io, parsed, result, () => table(['USERNAME', 'ROLES'], [[result.username, result.roles.join(', ')]]));
  } else if (command === 'overview') await summary(runtime.api, parsed, io);
  else if (command === 'service' || command === 'services') await serviceCommand(runtime, parsed, io, action, argument);
  else if (command === 'hardware') await hardwareCommand(runtime, parsed, io, action, argument);
  else if (command === 'instance' || command === 'instances') await instanceCommand(runtime, parsed, io, action, argument);
  else if (command === 'model' || command === 'models') await modelCommand(runtime, parsed, io, action, argument);
  else if (command === 'settings') await settingsCommand(runtime, parsed, io, action);
  else if (command === 'console-access') await consoleAccessCommand(runtime, parsed, io, action, argument);
  else if (command === 'license') await licenseCommand(runtime, parsed, io, action, argument);
  else if (command === 'user' || command === 'users') await userCommand(runtime, parsed, io, action, argument, extra);
  else if (command === 'api-key' || command === 'api-keys') await apiKeyCommand(runtime, parsed, io, action, argument);
  else if (command === 'kubernetes-access' || command === 'kubernetes') await kubernetesCommand(runtime, parsed, io, action, argument, extra);
  else if (command === 'status') await statusCommand(runtime, parsed, io);
  else if (command === 'tui') await (dependencies.runTui ?? runTui)(runtime, {
    color: !option(parsed, 'no-color'),
    refreshSeconds: integerOption(parsed, 'refresh', 15),
  });
  else if (command === 'console') {
    let switchUser = false;
    for (;;) {
      await ensureConsoleSession(runtime, io, dependencies, switchUser);
      const outcome = await (dependencies.runTui ?? runTui)(runtime, {
        color: !option(parsed, 'no-color'),
        refreshSeconds: integerOption(parsed, 'refresh', 15),
        // Set by the host launcher when its mouse helper feeds this terminal: the monitor shows no pointer itself.
        pointer: process.env.MAGICSTICK_CONSOLE_POINTER === '1',
        // Set by the host launcher: the folder shared with the host's USB-stick helper.
        transferDirectory: process.env.MAGICSTICK_CONSOLE_TRANSFER_DIR || undefined,
      });
      if (outcome !== 'switch-user' && outcome !== 'restart-session') break;
      switchUser = outcome === 'switch-user';
    }
  }
  else throw new Error(`Unknown command: ${command}. Run \`magicstick --help\` for usage.`);
  return 0;
};
