import {useState} from 'react';
import {useMutation, useQuery, useQueryClient} from '@tanstack/react-query';
import {
  canMutateRuntime,
  canAdminister,
  effectiveModuleStatus,
  flattenInstances,
  instanceCreatePayload,
  instanceHasCredentials,
  instanceModelRequired,
  instanceResourceLinks,
  instanceStorageDefault,
  missingApplicationModules,
  moduleResourceLinks,
  phaseInProgress,
  phaseNeedsAttention,
  titleFromKey,
  type FlatInstance,
} from '@magicstick/dashboard-core';
import type {
  ApplicationCatalogEntry,
  InstanceSharing,
  ModelsPayload,
  ModuleCatalogEntry,
  ModuleState,
  Session,
  SystemStatusPayload,
} from '@magicstick/dashboard-contracts';
import {api} from '../api';
import {Button, ConfirmDialog, Dialog, Empty, ErrorNotice, Field, Loading, Panel, ProgressBar, ResourceLinks, StatusBadge} from '../components';
import {InstanceSharingDialog, SharingFields} from './InstanceSharing';

type ApplicationOption = {id: string; label: string; definition: ApplicationCatalogEntry; missing: string[]};
type Credentials = {title: string; entries: Array<{key: string; value: string}>};

const CreateInstanceDialog = ({open, initialType, applications, models, instances, publicDomain, admin, onClose, onCreated}: {
  open: boolean;
  initialType?: string;
  applications: ApplicationOption[];
  models: string[];
  instances: FlatInstance[];
  publicDomain: string;
  admin: boolean;
  onClose: () => void;
  onCreated: () => Promise<void>;
}) => {
  const firstAvailable = applications.find((item) => !item.missing.length)?.id ?? '';
  const [type, setType] = useState(initialType && applications.some((item) => item.id === initialType && !item.missing.length) ? initialType : firstAvailable);
  const [name, setName] = useState('default');
  const [model, setModel] = useState(type === 'opencode' ? '' : models[0] ?? '');
  const [storage, setStorage] = useState(instanceStorageDefault(type));
  const [authentication, setAuthentication] = useState('sso');
  const [role, setRole] = useState('user');
  const [exposure, setExposure] = useState(type === 'opencode' ? 'local' : 'localAndPublic');
  const [sharing, setSharing] = useState<InstanceSharing>({mode: type === 'opencode' ? 'selected' : 'all', users: [], groups: []});
  const sharingAvailable = admin;
  const [adminEmail, setAdminEmail] = useState('admin@example.com');
  const [postgresStorage, setPostgresStorage] = useState('10Gi');
  const [maxConcurrentAgents, setMaxConcurrentAgents] = useState(2);
  const [openCodeEnabled, setOpenCodeEnabled] = useState(true);
  const [openClawEnabled, setOpenClawEnabled] = useState(false);
  const [openClawInstanceRef, setOpenClawInstanceRef] = useState('');
  const [hermesEnabled, setHermesEnabled] = useState(false);
  const [hermesInstanceRef, setHermesInstanceRef] = useState('');
  const [template, setTemplate] = useState('default-coder');
  const [chromaStorage, setChromaStorage] = useState('5Gi');
  const [searxngStorage, setSearxngStorage] = useState('1Gi');
  const [ntfyStorage, setNtfyStorage] = useState('1Gi');
  const current = applications.find((item) => item.id === type);
  const modelRequired = instanceModelRequired(type);
  const localWorkspace = type === 'opencode';
  const openClawInstances = instances.filter((item) => item.type === 'openclaw' && item.value.spec?.enabled !== false && String(item.value.status?.phase ?? '').toLowerCase() !== 'removing');
  const hermesInstances = instances.filter((item) => item.type === 'hermes' && item.value.spec?.enabled !== false && String(item.value.status?.phase ?? '').toLowerCase() !== 'removing');

  const mutation = useMutation({
    mutationFn: async () => {
      if (!type || current?.missing.length) throw new Error('Select an application whose required services are ready.');
      if (modelRequired && !models.includes(model)) throw new Error('Select a deployed chat model.');
      await api.createInstance(type, instanceCreatePayload({
        type, name, model, storage, authentication, role, exposure, sharing, adminEmail, postgresStorage, maxConcurrentAgents,
        openCodeEnabled, openClawEnabled, openClawInstanceRef, hermesEnabled, hermesInstanceRef, template, chromaStorage, searxngStorage, ntfyStorage,
      }, publicDomain));
    },
    onSuccess: async () => { await onCreated(); onClose(); },
  });

  return <Dialog open={open} title="Create Instance" description="Choose an application and configure only its supported values." onClose={onClose}>
    <form className="stack" onSubmit={(event) => { event.preventDefault(); mutation.mutate(); }}>
      <Field label="Application"><select value={type} onChange={(event) => {
        const next = event.target.value;
        if (next === 'opencode' || type === 'opencode') {
          setAuthentication('sso'); setExposure(next === 'opencode' ? 'local' : 'localAndPublic');
          setSharing({mode: next === 'opencode' ? 'selected' : 'all', users: [], groups: []});
          setModel(next === 'opencode' ? '' : models[0] ?? '');
        }
        setType(next); setStorage(instanceStorageDefault(next));
      }} required>
        <option value="">Select an available application</option>
        {applications.map((item) => <option key={item.id} value={item.id} disabled={Boolean(item.missing.length)}>{item.label}{item.missing.length ? ' · unavailable' : ''}</option>)}
      </select></Field>
      {current?.missing.length ? <div className="notice notice-warn">Required services are not ready: {current.missing.map(titleFromKey).join(', ')}.</div> : null}
      {type && !current?.missing.length && <>
        <div className="form-grid three">
          <Field label="Name"><input value={name} onChange={(event) => setName(event.target.value)} required pattern="[a-z0-9]([-a-z0-9]*[a-z0-9])?" maxLength={localWorkspace ? 44 : undefined} /></Field>
          {modelRequired && <Field label={type === 'paperclip' ? 'Default Model' : 'Model'}><select value={model} onChange={(event) => setModel(event.target.value)} required><option value="">No deployed chat model selected</option>{models.map((item) => <option key={item} value={item}>{item}</option>)}</select></Field>}
          {type === 'paperclip' && <Field label="Admin Email"><input type="email" value={adminEmail} onChange={(event) => setAdminEmail(event.target.value)} required /></Field>}
          {type === 'kubeopencode' && <Field label="Template"><input value={template} onChange={(event) => setTemplate(event.target.value)} required /></Field>}
          {!localWorkspace && <Field label="Access"><select value={authentication} onChange={(event) => {setAuthentication(event.target.value); if (event.target.value !== 'sso') setSharing({mode: 'all', users: [], groups: []});}}><option value="sso">SSO protected</option><option value="none">Public without login</option></select></Field>}
          <Field label="Minimum Role"><select value={role} onChange={(event) => setRole(event.target.value)}><option value="user">Authenticated user</option><option value="viewer">Viewer</option><option value="operator">Operator</option><option value="admin">Administrator</option></select></Field>
          {!localWorkspace && <Field label="Exposure"><select value={exposure} onChange={(event) => setExposure(event.target.value)}><option value="localAndPublic">Local and public hosts</option><option value="local">Local host only</option></select></Field>}
        </div>
        {admin && authentication === 'sso' && <>
          {localWorkspace && <p className="muted">Local only · Magic Stick SSO required</p>}
          <SharingFields key={localWorkspace ? 'opencode' : 'default'} value={sharing} onChange={setSharing} disabled={!sharingAvailable || mutation.isPending} usersOnly={localWorkspace} />
        </>}
        {type === 'paperclip' && <fieldset className="runtime-options"><legend>Agent runtimes</legend>
          <label className="check-field"><input type="checkbox" checked={openCodeEnabled} onChange={(event) => setOpenCodeEnabled(event.target.checked)} /> OpenCode</label>
          <label className="check-field"><input type="checkbox" checked={openClawEnabled} disabled={!openClawInstances.length} onChange={(event) => setOpenClawEnabled(event.target.checked)} /> OpenClaw Gateway</label>
          <Field label="OpenClaw Instance"><select value={openClawInstanceRef} disabled={!openClawEnabled} onChange={(event) => setOpenClawInstanceRef(event.target.value)}><option value="">Select instance</option>{openClawInstances.map((item) => <option key={item.name}>{item.name}</option>)}</select></Field>
          <label className="check-field"><input type="checkbox" checked={hermesEnabled} disabled={!hermesInstances.length} onChange={(event) => setHermesEnabled(event.target.checked)} /> Hermes Gateway</label>
          <Field label="Hermes Instance"><select value={hermesInstanceRef} disabled={!hermesEnabled} onChange={(event) => setHermesInstanceRef(event.target.value)}><option value="">Select instance</option>{hermesInstances.map((item) => <option key={item.name}>{item.name}</option>)}</select></Field>
        </fieldset>}
        {type !== 'kubeopencode' && <details className="details-panel form-details"><summary><span><strong>Configure</strong><small>Storage and runtime limits</small></span><span>Show</span></summary><div className="form-grid details-content">
          <Field label="Storage"><input value={storage} onChange={(event) => setStorage(event.target.value)} /></Field>
          {type === 'paperclip' && <><Field label="Postgres"><input value={postgresStorage} onChange={(event) => setPostgresStorage(event.target.value)} /></Field><Field label="Parallel Agents"><input type="number" min="1" max="10" value={maxConcurrentAgents} onChange={(event) => setMaxConcurrentAgents(Number(event.target.value))} /></Field></>}
          {type === 'odysseus' && <><Field label="Chroma"><input value={chromaStorage} onChange={(event) => setChromaStorage(event.target.value)} /></Field><Field label="SearXNG"><input value={searxngStorage} onChange={(event) => setSearxngStorage(event.target.value)} /></Field><Field label="ntfy"><input value={ntfyStorage} onChange={(event) => setNtfyStorage(event.target.value)} /></Field></>}
        </div></details>}
      </>}
      <ErrorNotice error={mutation.error} />
      <div className="form-actions"><Button type="button" variant="ghost" onClick={onClose}>Cancel</Button><Button variant="primary" disabled={!type || Boolean(current?.missing.length) || (modelRequired && !models.includes(model)) || mutation.isPending}>Create {current?.label ?? 'Instance'}</Button></div>
    </form>
  </Dialog>;
};

const savedParameters = (state?: ModuleState) => Object.fromEntries(Object.entries((state?.parameters ?? {}) as Record<string, unknown>)
  .map(([key, value]) => [key, typeof value === 'object' && value ? String((value as Record<string, unknown>).size ?? (value as Record<string, unknown>).storageSize ?? '') : String(value ?? '')]));
const modelChoices = (models: ModelsPayload['models'], type?: string) => [...new Set((models ?? [])
  .filter((model) => model.type === type).map((model) => model.id ?? model.name ?? '').filter(Boolean))].sort();
const invalidModelParameter = (catalog: ModuleCatalogEntry | undefined, values: Record<string, string>, models: ModelsPayload['models']) =>
  catalog?.parameters?.some((parameter) => parameter.type === 'model' && values[parameter.name]
    && !modelChoices(models, parameter.modelType).includes(values[parameter.name]!)) ?? false;

const ModuleParameters = ({catalog, values, models, onChange}: {catalog?: ModuleCatalogEntry; values: Record<string, string>; models: ModelsPayload['models']; onChange: (values: Record<string, string>) => void}) => {
  if (!catalog?.parameters?.length) return null;
  return <details className="module-parameters"><summary>Configure</summary><div className="form-grid">{catalog.parameters.map((parameter) => {
    const choices = modelChoices(models, parameter.modelType), value = values[parameter.name] ?? '';
    return <div key={parameter.name}><Field label={parameter.label ?? titleFromKey(parameter.name)}>{parameter.type === 'model'
      ? <select value={value} onChange={(event) => onChange({...values, [parameter.name]: event.target.value})}>
        <option value="">Use catalog default{!choices.length ? ' · no model available' : ''}</option>
        {value && !choices.includes(value) && <option value={value} disabled>{value} · unavailable</option>}
        {choices.map((model) => <option key={model} value={model}>{model}</option>)}
      </select>
      : <input type={parameter.type ?? 'text'} placeholder={parameter.placeholder} value={value} onChange={(event) => onChange({...values, [parameter.name]: event.target.value})} />}
    </Field>{parameter.description && <small className="muted">{parameter.description}</small>}
    {parameter.type === 'model' && value && !choices.includes(value) && <p role="alert">Choose an available {parameter.modelType} model or use the catalog default.</p>}</div>;
  })}</div></details>;
};

export const ServicesPage = ({session}: {session: Session}) => {
  const queryClient = useQueryClient();
  const moduleQuery = useQuery({queryKey: ['modules'], queryFn: () => api.modules()});
  const instanceQuery = useQuery({queryKey: ['instances'], queryFn: () => api.instances()});
  const modelQuery = useQuery({queryKey: ['models'], queryFn: () => api.models()});
  const statusQuery = useQuery({queryKey: ['status'], queryFn: () => api.status()});
  const settingsQuery = useQuery({queryKey: ['settings'], queryFn: () => api.settings()});
  const [create, setCreate] = useState<{open: boolean; type?: string}>({open: false});
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const [filter, setFilter] = useState<'all' | 'applications' | 'runtime' | 'platform'>('all');
  const [credentials, setCredentials] = useState<Credentials | null>(null);
  const [removeTarget, setRemoveTarget] = useState('');
  const [stopTarget, setStopTarget] = useState<{name: string; revision: string}>();
  const [sharingTarget, setSharingTarget] = useState('');
  const [operationError, setOperationError] = useState<unknown>(null);
  const [parameters, setParameters] = useState<Record<string, Record<string, string>>>({});
  const mutable = canMutateRuntime(session);
  const admin = canAdminister(session);

  const refresh = async () => { await Promise.all([
    queryClient.invalidateQueries({queryKey: ['modules']}), queryClient.invalidateQueries({queryKey: ['instances']}),
    queryClient.invalidateQueries({queryKey: ['models']}), queryClient.invalidateQueries({queryKey: ['status']}),
    queryClient.invalidateQueries({queryKey: ['instance-access']}),
  ]); };
  const moduleMutation = useMutation({
    mutationFn: ({name, enabled}: {name: string; enabled: boolean}) => enabled ? api.enableModule(name, parameters[name] ?? savedParameters(moduleQuery.data?.modules?.[name])) : api.disableModule(name),
    onSuccess: refresh, onError: setOperationError,
  });
  const removeMutation = useMutation({mutationFn: (name: string) => api.removeInstance(name), onSuccess: async () => { setRemoveTarget(''); await refresh(); }, onError: setOperationError});
  const powerMutation = useMutation({
    mutationFn: ({name, revision, enabled}: {name: string; revision: string; enabled: boolean}) => api.setOpenCodeInstancePower(name, enabled, revision),
    onSuccess: async () => {setStopTarget(undefined); await refresh();}, onError: setOperationError,
  });

  const error = moduleQuery.error ?? instanceQuery.error ?? modelQuery.error ?? statusQuery.error ?? settingsQuery.error;
  if (error) return <ErrorNotice error={error} />;
  if ([moduleQuery, instanceQuery, modelQuery, statusQuery, settingsQuery].some((item) => item.isPending)) return <Loading />;

  const catalog = moduleQuery.data?.catalogJson?.modules ?? {};
  const moduleStates = moduleQuery.data?.modules ?? {};
  const definitions = moduleQuery.data?.catalogJson?.applications ?? {};
  const allInstances = flattenInstances(instanceQuery.data);
  const applications: ApplicationOption[] = Object.entries(definitions).map(([id, definition]) => ({
    id, label: definition.displayName ?? titleFromKey(id), definition,
    missing: missingApplicationModules(definition, moduleStates, catalog),
  })).sort((a, b) => a.label.localeCompare(b.label));
  const creatableApps = applications.filter((item) => item.id !== 'opencode' || admin);
  const modelPayload = modelQuery.data as ModelsPayload;
  const deployedModels = [...new Set((modelPayload.models ?? []).filter((model) => String(model.type ?? '').toLowerCase() === 'chat').map((model) => model.id ?? model.name ?? '').filter(Boolean))].sort();
  const primaryModules = new Set(applications.map((item) => item.definition.requiredModules?.[0]).filter(Boolean));
  const moduleEntries = Object.entries(moduleStates).sort(([a], [b]) => (catalog[a]?.order ?? 9999) - (catalog[b]?.order ?? 9999));

  const hardwareState = (id: string, state: ModuleState) => effectiveModuleStatus(
    id,
    state,
    statusQuery.data,
    (modelPayload.vram as {available?: boolean} | undefined)?.available,
  );

  const moduleControls = (id: string, state: ModuleState, spec?: ModuleCatalogEntry, withStatus = true) => {
    const status = hardwareState(id, state);
    const phase = status.phase ?? (spec?.activationMode === 'static' && state.enabled ? 'Ready' : state.enabled ? 'Requested' : 'Disabled');
    const supportsCredentials = Boolean(spec?.credentials?.provider);
    const canToggle = mutable && (state.activationMode ?? spec?.activationMode) === 'moduleactivation';
    return <div className="actions">{withStatus && <StatusBadge phase={phase} />}
      {supportsCredentials && state.enabled && mutable && String(phase).toLowerCase() !== 'removing' && <Button variant="ghost" onClick={async () => { try { const result = await api.moduleCredentials(id); setCredentials({title: result.title ?? spec?.displayName ?? id, entries: result.credentials ?? []}); } catch (reason) { setOperationError(reason); } }}>Credentials</Button>}
      {canToggle && <Button variant={state.enabled ? 'danger' : 'primary'} disabled={moduleMutation.isPending || phaseInProgress(phase) || !state.enabled && invalidModelParameter(spec, parameters[id] ?? savedParameters(state), modelPayload.models)} onClick={() => moduleMutation.mutate({name: id, enabled: !state.enabled})}>{state.enabled ? 'Disable' : 'Enable'}</Button>}
    </div>;
  };

  const moduleCard = ([id, state]: [string, ModuleState]) => {
    const spec = catalog[id]; const status = hardwareState(id, state);
    const phase = status.phase ?? (spec?.activationMode === 'static' && state.enabled ? 'Ready' : state.enabled ? 'Requested' : 'Disabled');
    const links = moduleResourceLinks(id, spec, statusQuery.data as SystemStatusPayload);
    const saved = savedParameters(state);
    const parameterValues = parameters[id] ?? saved;
    return <Panel key={id} title={state.displayName ?? spec?.displayName ?? titleFromKey(id)} meta={id} actions={moduleControls(id, state, spec)}>
      {(status.message || spec?.description) && <p className="muted">{String(status.message || spec?.description)}</p>}
      {(phaseInProgress(phase) || phaseNeedsAttention(phase)) && <ProgressBar phase={phase} enabled={state.enabled} message={status.message} />}
      <ResourceLinks links={links} />
      {!state.enabled && <ModuleParameters catalog={spec} models={modelPayload.models} values={parameterValues} onChange={(value) => setParameters((current) => ({...current, [id]: value}))} />}
    </Panel>;
  };

  const instanceCard = (item: FlatInstance) => {
    const enabled = item.value.spec?.enabled !== false;
    const phase = item.value.status?.phase ?? (enabled ? 'Requested' : 'Suspended');
    const access = item.value.spec?.access?.authentication === 'none' ? 'public without login' : `SSO: ${item.value.spec?.access?.role ?? 'user'}`;
    const credentialsAvailable = instanceHasCredentials(item.type) && String(phase).toLowerCase() !== 'removing';
    const restricted = item.value.spec?.access?.sharing?.mode === 'selected';
    const revision = item.value.metadata?.resourceVersion;
    const workspace = item.type === 'opencode';
    return <article className="service-instance" key={item.name}><div className="service-row"><div><strong>{item.name}</strong><small>{item.value.spec?.targetNamespace ?? 'ai'} · {access}</small></div><div className="actions"><StatusBadge phase={phase} />
      {credentialsAvailable && mutable && <Button variant="ghost" onClick={async () => { try { const result = await api.instanceCredentials(item.name); setCredentials({title: result.title ?? item.name, entries: result.credentials ?? []}); } catch (reason) { setOperationError(reason); } }}>Credentials</Button>}
      {admin && String(phase).toLowerCase() !== 'removing' && <Button variant="ghost" onClick={() => setSharingTarget(item.name)}>Sharing</Button>}
      {workspace && admin && revision && String(phase).toLowerCase() !== 'removing' && (enabled
        ? <Button variant="ghost" disabled={powerMutation.isPending} onClick={() => {powerMutation.reset(); setStopTarget({name: item.name, revision});}}>Stop</Button>
        : <Button variant="primary" disabled={powerMutation.isPending || phase !== 'Suspended'} onClick={() => powerMutation.mutate({name: item.name, revision, enabled: true})}>Start</Button>)}
      {mutable && (!restricted || admin) && String(phase).toLowerCase() !== 'removing' && <Button variant="danger" onClick={() => setRemoveTarget(item.name)}>Remove</Button>}
    </div></div>
      {restricted && <p className="muted">{workspace ? 'Selected users only · shared workspace' : 'Selected users and groups'}</p>}
      {(phaseInProgress(phase) || phaseNeedsAttention(phase)) && <ProgressBar phase={phase} enabled={enabled} message={item.value.status?.message} />}
      {item.value.status?.message && String(phase).toLowerCase() !== 'ready' && <p className="muted">{item.value.status.message}</p>}
      <ResourceLinks links={instanceResourceLinks(item.value, statusQuery.data)} />
    </article>;
  };

  const applicationCards = applications.map((application) => {
    const primaryId = application.definition.requiredModules?.[0] ?? '';
    const primary = moduleStates[primaryId]; const spec = catalog[primaryId];
    const items = allInstances.filter((item) => item.type === application.id);
    const isExpanded = expanded[application.id] ?? false;
    const ready = !application.missing.length;
    const stateStatus = primary ? hardwareState(primaryId, primary) : {};
    const phase = ready ? 'Ready' : stateStatus.phase ?? (primary?.enabled ? 'Waiting' : 'Disabled');
    const instanceUrls = new Set(items.flatMap((item) => instanceResourceLinks(item.value, statusQuery.data))
      .map((link) => link.url.replace(/\/$/, '')));
    const links = (primaryId ? moduleResourceLinks(primaryId, spec, statusQuery.data) : [])
      .filter((link) => !instanceUrls.has(link.url.replace(/\/$/, '')));
    return <Panel key={application.id} className="service-application" title={<span className="service-title"><span>{application.label}</span>{items.length > 0 && <Button variant="ghost" aria-expanded={isExpanded} onClick={() => setExpanded((current) => ({...current, [application.id]: !isExpanded}))}>{isExpanded ? '▾ Hide' : '▸ Show'}</Button>}</span>} meta={`Module · ${items.length} instance${items.length === 1 ? '' : 's'}`} actions={<><StatusBadge phase={phase} />{mutable && ready && deployedModels.length > 0 && (application.id !== 'opencode' || admin) && <Button variant="primary" onClick={() => setCreate({open: true, type: application.id})}>New Instance</Button>}{primary && moduleControls(primaryId, primary, spec, false)}</>}>
      {application.missing.length > 0 && <p className="muted">Required services are not ready: {application.missing.map((id) => catalog[id]?.displayName ?? titleFromKey(id)).join(', ')}.</p>}
      {(phaseInProgress(phase) || phaseNeedsAttention(phase)) && <ProgressBar phase={phase} enabled={primary?.enabled} message={stateStatus.message} />}
      <ResourceLinks links={links} />
      {primary && !primary.enabled && <ModuleParameters catalog={spec} models={modelPayload.models} values={parameters[primaryId] ?? savedParameters(primary)} onChange={(value) => setParameters((current) => ({...current, [primaryId]: value}))} />}
      {isExpanded && <div className="service-instance-list">{items.map(instanceCard)}</div>}
    </Panel>;
  });

  const standaloneApps = moduleEntries.filter(([id]) => !primaryModules.has(id) && catalog[id]?.group === 'apps');
  const runtime = moduleEntries.filter(([id]) => !primaryModules.has(id) && catalog[id]?.group === 'runtime');
  const platform = moduleEntries.filter(([id]) => !primaryModules.has(id) && !['apps', 'runtime'].includes(catalog[id]?.group ?? 'other'));
  const show = (section: typeof filter) => filter === 'all' || filter === section;

  return <div className="stack">
    <div className="section-title"><div><h2>Services</h2><p>{moduleEntries.filter(([, state]) => state.enabled).length} modules enabled · {allInstances.length} instance{allInstances.length === 1 ? '' : 's'}</p></div>{mutable && <Button variant="primary" disabled={!creatableApps.some((item) => !item.missing.length) || !deployedModels.length} onClick={() => setCreate({open: true})}>Create Instance</Button>}</div>
    <div className="filter-bar" role="group" aria-label="Service category">{(['all', 'applications', 'runtime', 'platform'] as const).map((id) => <Button key={id} variant={filter === id ? 'primary' : 'ghost'} aria-pressed={filter === id} onClick={() => setFilter(id)}>{id === 'all' ? 'All' : id === 'runtime' ? 'AI Runtime' : titleFromKey(id)}</Button>)}</div>
    <ErrorNotice error={operationError} />
    {show('applications') && <section className="stack compact"><div className="section-title"><div><h2>Applications</h2><p>{applications.length + standaloneApps.length} services · {allInstances.length} instances</p></div></div>{applicationCards}{standaloneApps.map(moduleCard)}{!applications.length && !standaloneApps.length && <Empty>No application services are catalogued.</Empty>}</section>}
    {show('runtime') && <section className="stack compact"><div className="section-title"><div><h2>AI Runtime</h2><p>{runtime.length} module{runtime.length === 1 ? '' : 's'}</p></div></div>{runtime.map(moduleCard)}{!runtime.length && <Empty>No shared AI runtime modules are catalogued.</Empty>}</section>}
    {show('platform') && <details className="details-panel" open={filter === 'platform'}><summary><span><strong>Platform &amp; Operators</strong><small>{platform.length} technical module{platform.length === 1 ? '' : 's'}</small></span><span>Show</span></summary><div className="stack compact details-content">{platform.map(moduleCard)}</div></details>}
    <CreateInstanceDialog key={`${create.open}-${create.type ?? 'all'}`} open={create.open} initialType={create.type} applications={creatableApps} models={deployedModels} instances={allInstances} publicDomain={settingsQuery.data?.publicDomain ?? 'magicstick.example.com'} admin={admin} onClose={() => setCreate({open: false})} onCreated={refresh} />
    {sharingTarget && <InstanceSharingDialog name={sharingTarget} onClose={() => setSharingTarget('')} onSaved={refresh} />}
    <Dialog open={Boolean(credentials)} title={credentials?.title ?? 'Credentials'} description="Sensitive values are shown only on request." onClose={() => setCredentials(null)}><dl className="credential-list">{credentials?.entries.map((entry) => <div key={entry.key}><dt>{entry.key}</dt><dd><code>{entry.value}</code></dd></div>)}</dl></Dialog>
    <ConfirmDialog key={removeTarget} open={Boolean(removeTarget)} title="Remove instance" description={`Remove ${removeTarget}? Its reconciled application resources will be removed by the operator.`} confirmLabel="Remove" busy={removeMutation.isPending} error={removeMutation.error} onClose={() => setRemoveTarget('')} onConfirm={() => removeMutation.mutate(removeTarget)} />
    <ConfirmDialog open={Boolean(stopTarget)} title="Stop OpenCode" description="This closes active streams and terminals. The workspace files and saved sessions are retained." confirmLabel="Stop" busy={powerMutation.isPending} error={powerMutation.error} onClose={() => setStopTarget(undefined)} onConfirm={() => {if (stopTarget) powerMutation.mutate({...stopTarget, enabled: false});}} />
  </div>;
};
