import {useId, useState} from 'react';
import {useMutation, useQuery, useQueryClient} from '@tanstack/react-query';
import {
  canMutateRuntime,
  canAdminister,
  effectiveModuleStatus,
  flattenInstances,
  initialInstanceDraft,
  instanceCreatePayload,
  instanceHasCredentials,
  instanceModelRequired,
  instanceResourceLinks,
  missingApplicationModules,
  moduleResourceLinks,
  phaseInProgress,
  phaseNeedsAttention,
  pipecatLanguageMaxLength,
  pipecatLanguageProblem,
  pipecatSpeechDraft,
  pipecatSpeechKinds,
  pipecatSpeechOptions,
  pipecatSpeechProblem,
  switchInstanceDraftApplication,
  switchPipecatSpeechSource,
  titleFromKey,
  type FlatInstance,
  type InstanceDraft,
  type PipecatSpeechOptions,
} from '@magicstick/dashboard-core';
import type {
  ApplicationCatalogEntry,
  ModelsPayload,
  ModuleCatalogEntry,
  ModuleState,
  Session,
  SystemStatusPayload,
} from '@magicstick/dashboard-contracts';
import {api} from '../api';
import {Button, ConfirmDialog, Dialog, Empty, ErrorNotice, Field, Loading, Panel, ProgressBar, ResourceLinks, StatusBadge} from '../components';
import {InstanceSharingDialog, SharingFields} from './InstanceSharing';
import {OpenCodeToolPermissionsDialog} from './OpenCodeToolPermissions';

type ApplicationOption = {id: string; label: string; definition: ApplicationCatalogEntry; missing: string[]};
type Credentials = {title: string; entries: Array<{key: string; value: string}>};

const CreateInstanceDialog = ({open, initialType, editing, applications, models, speechModels, instances, publicDomain, admin, onClose, onCreated}: {
  open: boolean;
  initialType?: string;
  editing?: FlatInstance;
  applications: ApplicationOption[];
  models: string[];
  speechModels: PipecatSpeechOptions;
  instances: FlatInstance[];
  publicDomain: string;
  admin: boolean;
  onClose: () => void;
  onCreated: () => Promise<void>;
}) => {
  const [draft, setDraft] = useState(() => {
    if (editing) {
      const spec = editing.value.spec;
      const values = spec?.values ?? {};
      const draft = initialInstanceDraft('pipecat', String(values.model ?? ''));
      draft.name = editing.name.replace(/^pipecat-/, '');
      draft.role = spec?.access?.role ?? 'user';
      draft.exposure = spec?.access?.exposure ?? 'local';
      draft.speech = pipecatSpeechDraft(values, speechModels);
      return draft;
    }
    const firstAvailable = applications.find((item) => !item.missing.length)?.id ?? '';
    const type = initialType && applications.some((item) => item.id === initialType && !item.missing.length) ? initialType : firstAvailable;
    return initialInstanceDraft(type, type === 'opencode' ? '' : models[0] ?? '');
  });
  const edit = (values: Partial<InstanceDraft>) => setDraft((currentDraft) => ({...currentDraft, ...values}));
  const {type, name, model, storage, authentication, role, exposure, sharing, adminEmail,
    postgresStorage, maxConcurrentAgents, openCodeEnabled, openClawEnabled, openClawInstanceRef,
    hermesEnabled, hermesInstanceRef, chromaStorage, searxngStorage, ntfyStorage} = draft;
  const current = applications.find((item) => item.id === type);
  const modelRequired = instanceModelRequired(type);
  const localWorkspace = type === 'opencode';
  const accessPolicyId = useId();
  const speechHintId = useId();
  const languageProblem = pipecatLanguageProblem(draft.speech.language);
  const available = Boolean(current && !current.missing.length);
  const openClawInstances = instances.filter((item) => item.type === 'openclaw' && item.value.spec?.enabled !== false && String(item.value.status?.phase ?? '').toLowerCase() !== 'removing');
  const hermesInstances = instances.filter((item) => item.type === 'hermes' && item.value.spec?.enabled !== false && String(item.value.status?.phase ?? '').toLowerCase() !== 'removing');

  const mutation = useMutation({
    mutationFn: async () => {
      if (!available) throw new Error('Select an application whose required services are ready.');
      if (modelRequired && !models.includes(model)) throw new Error('Select a deployed chat model.');
      if (type === 'pipecat') {
        const problem = pipecatSpeechProblem(draft.speech, speechModels);
        if (problem) throw new Error(problem);
      }
      const payload = instanceCreatePayload(draft, publicDomain);
      if (editing) payload.expectedRevision = editing.value.metadata?.resourceVersion;
      await api.createInstance(type, payload);
    },
    onSuccess: async () => { await onCreated(); onClose(); },
  });
  const canSubmit = available && (!modelRequired || models.includes(model))
    && (type !== 'pipecat' || !pipecatSpeechProblem(draft.speech, speechModels)) && !mutation.isPending;

  return <Dialog open={open} title={editing ? 'Edit Pipecat' : 'Create Instance'} description="Choose an application and configure only its supported values." onClose={onClose}>
    <form className="stack" onSubmit={(event) => { event.preventDefault(); if (canSubmit) mutation.mutate(); }}>
      <Field label="Application"><select value={type} disabled={!!editing || mutation.isPending} onChange={(event) => {
        const next = event.target.value;
        setDraft((currentDraft) => switchInstanceDraftApplication(currentDraft, next, models[0]));
        mutation.reset();
      }} required>
        <option value="">Select an available application</option>
        {applications.map((item) => <option key={item.id} value={item.id} disabled={Boolean(item.missing.length)}>{item.label}{item.missing.length ? ' · unavailable' : ''}</option>)}
      </select></Field>
      {current?.missing.length ? <div className="notice notice-warn">Required services are not ready: {current.missing.map(titleFromKey).join(', ')}.</div> : null}
      {type && !current && <div className="notice notice-warn">This application is no longer available. Choose another application.</div>}
      {available && <>
        <div className="form-grid three">
          <Field label="Name"><input disabled={!!editing} value={name} onChange={(event) => edit({name: event.target.value})} required pattern="[a-z0-9]([-a-z0-9]*[a-z0-9])?" maxLength={localWorkspace ? 44 : undefined} /></Field>
          {modelRequired && <Field label={type === 'paperclip' ? 'Default Model' : 'Model'}><select value={model} onChange={(event) => edit({model: event.target.value})} required><option value="">No deployed chat model selected</option>{models.map((item) => <option key={item} value={item}>{item}</option>)}</select></Field>}
          {type === 'paperclip' && <Field label="Admin Email"><input type="email" value={adminEmail} onChange={(event) => edit({adminEmail: event.target.value})} required /></Field>}
          <Field label="Access"><select value={authentication} disabled={localWorkspace || type === 'pipecat'} aria-describedby={localWorkspace ? accessPolicyId : undefined} onChange={(event) => {
            const authentication = event.target.value;
            edit(authentication === 'sso' ? {authentication} : {authentication, sharing: {mode: 'all', users: [], groups: []}});
          }}><option value="sso">SSO protected</option><option value="none" disabled={localWorkspace}>Public without login</option></select></Field>
          <Field label="Minimum Role"><select value={role} onChange={(event) => edit({role: event.target.value})}><option value="user">Authenticated user</option><option value="viewer">Viewer</option><option value="operator">Operator</option><option value="admin">Administrator</option></select></Field>
          <Field label="Exposure"><select value={exposure} disabled={localWorkspace} aria-describedby={localWorkspace ? accessPolicyId : undefined} onChange={(event) => edit({exposure: event.target.value})}>
            <option value="localAndPublic" disabled={localWorkspace}>Local and public hosts</option><option value="local">Local host only</option>
          </select></Field>
        </div>
        {localWorkspace && <p className="muted" id={accessPolicyId}>OpenCode requires Magic Stick SSO and is only available on the local network.</p>}
        {admin && !editing && authentication === 'sso' && <SharingFields key={localWorkspace ? 'opencode' : 'default'} value={sharing}
          onChange={(sharing) => edit({sharing})} disabled={mutation.isPending} sharedWorkspace={localWorkspace} />}
        {type === 'paperclip' && <fieldset className="runtime-options"><legend>Agent runtimes</legend>
          <label className="check-field"><input type="checkbox" checked={openCodeEnabled} onChange={(event) => edit({openCodeEnabled: event.target.checked})} /> OpenCode</label>
          <label className="check-field"><input type="checkbox" checked={openClawEnabled} disabled={!openClawInstances.length} onChange={(event) => edit({openClawEnabled: event.target.checked})} /> OpenClaw Gateway</label>
          <Field label="OpenClaw Instance"><select value={openClawInstanceRef} disabled={!openClawEnabled} onChange={(event) => edit({openClawInstanceRef: event.target.value})}><option value="">Select instance</option>{openClawInstances.map((item) => <option key={item.name}>{item.name}</option>)}</select></Field>
          <label className="check-field"><input type="checkbox" checked={hermesEnabled} disabled={!hermesInstances.length} onChange={(event) => edit({hermesEnabled: event.target.checked})} /> Hermes Gateway</label>
          <Field label="Hermes Instance"><select value={hermesInstanceRef} disabled={!hermesEnabled} onChange={(event) => edit({hermesInstanceRef: event.target.value})}><option value="">Select instance</option>{hermesInstances.map((item) => <option key={item.name}>{item.name}</option>)}</select></Field>
        </fieldset>}
        {type === 'pipecat' ? <fieldset><legend>Speech models</legend>
          <p>Choose models from LiteLLM or connect an OpenAI-compatible service in the ai namespace.</p>
          <div className="form-grid">
            {pipecatSpeechKinds.map(kind => {
              const label = kind.toUpperCase(), source = `${kind}Source` as const;
              const service = `${kind}Service` as const, modelKey = `${kind}Model` as const;
              const value = draft.speech[modelKey], choices = speechModels[kind];
              const missing = !choices.includes(value);
              return <div key={kind} className="stack">
                <Field label={`${label} source`}><select value={draft.speech[source]} onChange={event =>
                  setDraft(current => ({...current, speech: switchPipecatSpeechSource(current.speech, kind, event.target.value === 'direct' ? 'direct' : 'litellm')}))}>
                  <option value="litellm">LiteLLM</option>
                  <option value="direct">Direct service (advanced)</option>
                </select></Field>
                {draft.speech[source] === 'litellm' ? <>
                  <Field label={`${label} model`}><select required value={value} disabled={!choices.length}
                    aria-describedby={!choices.length || (value && missing) ? `${speechHintId}-${kind}` : undefined}
                    onChange={event => edit({speech: {...draft.speech, [modelKey]: event.target.value}})}>
                    <option value="">{choices.length ? `Select ${label} model` : `No ${label} models available`}</option>
                    {value && missing && <option value={value} disabled>{value} · unavailable</option>}
                    {choices.map(alias => <option key={alias} value={alias}>{speechModels.labels?.[alias] ?? alias}</option>)}
                  </select></Field>
                  {(!choices.length || (value && missing) || speechModels.unavailable?.[kind]) && <small className="muted" id={`${speechHintId}-${kind}`}>
                    {value && missing ? 'The saved model is no longer available. Select another model.'
                      : speechModels.unavailable?.[kind] ?? `Register an ${label} model in LiteLLM or choose Direct service.`}
                  </small>}
                </> : <>
                  <Field label={`${label} service`}><input required value={draft.speech[service]} placeholder="service:port"
                    onChange={event => edit({speech: {...draft.speech, [service]: event.target.value}})} /></Field>
                  <Field label={kind === 'stt' ? 'STT model' : 'TTS model (optional)'}><input required={kind === 'stt'} value={value}
                    onChange={event => edit({speech: {...draft.speech, [modelKey]: event.target.value}})} /></Field>
                </>}
                {kind === 'stt' ? <>
                  <Field label="Language"><input required value={draft.speech.language}
                    maxLength={pipecatLanguageMaxLength} placeholder="e.g. pl or pt-BR" spellCheck={false} autoCapitalize="none"
                    aria-invalid={Boolean(languageProblem)} aria-describedby={`${speechHintId}-language`}
                    onChange={event => edit({speech: {...draft.speech, language: event.target.value}})} /></Field>
                  <small className="muted" id={`${speechHintId}-language`}>
                    {languageProblem ?? 'Use a language code supported by the selected STT model or service.'}
                  </small>
                </> : <Field label="Voice"><input required value={draft.speech.voice}
                  list={draft.speech.ttsSource === 'litellm' && speechModels.voices?.[draft.speech.ttsModel]?.length ? `${speechHintId}-voices` : undefined}
                  onChange={event => edit({speech: {...draft.speech, voice: event.target.value}})} />
                  <datalist id={`${speechHintId}-voices`}>
                    {speechModels.voices?.[draft.speech.ttsModel]?.map(voice => <option key={voice} value={voice} />)}
                  </datalist>
                </Field>}
              </div>;
            })}
          </div>
          <Field label="Import YAML file"><input type="file" accept=".yaml,.yml" onChange={async event => {
            const file = event.target.files?.[0];
            if (!file) return;
            const flow = await file.text();
            setDraft(current => ({...current, speech: {...current.speech, flow}}));
          }} /></Field>
          <Field label="Flow YAML"><textarea rows={6} placeholder="Leave empty for the example flow" value={draft.speech.flow}
            onChange={event => edit({speech: {...draft.speech, flow: event.target.value}})} /></Field>
          <p>Import a standalone graph here. Use Flows Editor after creation to add Python handlers and variables.</p>
        </fieldset> : <details className="details-panel form-details"><summary><span><strong>Configure</strong><small>Storage and runtime limits</small></span><span>Show</span></summary><div className="form-grid details-content">
          <Field label="Storage"><input value={storage} onChange={(event) => edit({storage: event.target.value})} /></Field>
          {type === 'paperclip' && <><Field label="Postgres"><input value={postgresStorage} onChange={(event) => edit({postgresStorage: event.target.value})} /></Field><Field label="Parallel Agents"><input type="number" min="1" max="10" value={maxConcurrentAgents} onChange={(event) => edit({maxConcurrentAgents: Number(event.target.value)})} /></Field></>}
          {type === 'odysseus' && <><Field label="Chroma"><input value={chromaStorage} onChange={(event) => edit({chromaStorage: event.target.value})} /></Field><Field label="SearXNG"><input value={searxngStorage} onChange={(event) => edit({searxngStorage: event.target.value})} /></Field><Field label="ntfy"><input value={ntfyStorage} onChange={(event) => edit({ntfyStorage: event.target.value})} /></Field></>}
        </div></details>}
      </>}
      <ErrorNotice error={mutation.error} />
      <div className="form-actions"><Button type="button" variant="ghost" onClick={onClose}>Cancel</Button><Button variant="primary" disabled={!canSubmit}>{editing ? 'Save changes' : 'Create ' + (current?.label ?? 'Instance')}</Button></div>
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
  const [create, setCreate] = useState<{open: boolean; type?: string; editing?: FlatInstance}>({open: false});
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const [filter, setFilter] = useState<'all' | 'applications' | 'runtime' | 'platform'>('all');
  const [credentials, setCredentials] = useState<Credentials | null>(null);
  const [removeTarget, setRemoveTarget] = useState('');
  const [stopTarget, setStopTarget] = useState<{name: string; revision: string}>();
  const [sharingTarget, setSharingTarget] = useState('');
  const [toolPermissionsTarget, setToolPermissionsTarget] = useState('');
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
  const creatableApps = applications.filter((item) => !['opencode', 'pipecat'].includes(item.id) || admin);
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
      {admin && item.type === 'pipecat' && revision && enabled && <Button variant="ghost" onClick={() => setCreate({open: true, type: item.type, editing: item})}>Edit Pipecat</Button>}
      {admin && item.type === 'pipecat' && revision && enabled &&
        <a target="_blank" rel="noopener noreferrer" href={'/?pipecat-flow=' + encodeURIComponent(item.name.replace(/^pipecat-/, ''))}>Flows Editor ↗</a>}
      {credentialsAvailable && mutable && <Button variant="ghost" onClick={async () => { try { const result = await api.instanceCredentials(item.name); setCredentials({title: result.title ?? item.name, entries: result.credentials ?? []}); } catch (reason) { setOperationError(reason); } }}>Credentials</Button>}
      {admin && String(phase).toLowerCase() !== 'removing' && <Button variant="ghost" onClick={() => setSharingTarget(item.name)}>Sharing</Button>}
      {workspace && String(phase).toLowerCase() !== 'removing' && <Button variant="ghost" onClick={() => setToolPermissionsTarget(item.name)}>Tool permissions</Button>}
      {workspace && admin && revision && String(phase).toLowerCase() !== 'removing' && (enabled
        ? <Button variant="ghost" disabled={powerMutation.isPending} onClick={() => {powerMutation.reset(); setStopTarget({name: item.name, revision});}}>Stop</Button>
        : <Button variant="primary" disabled={powerMutation.isPending || phase !== 'Suspended'} onClick={() => powerMutation.mutate({name: item.name, revision, enabled: true})}>Start</Button>)}
      {mutable && (!restricted || admin) && String(phase).toLowerCase() !== 'removing' && <Button variant="danger" onClick={() => setRemoveTarget(item.name)}>Remove</Button>}
    </div></div>
      {restricted && <p className="muted">{workspace ? 'Selected users and groups · shared workspace' : 'Selected users and groups'}</p>}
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
    return <Panel key={application.id} className="service-application" title={<span className="service-title"><span>{application.label}</span>{items.length > 0 && <Button variant="ghost" aria-expanded={isExpanded} onClick={() => setExpanded((current) => ({...current, [application.id]: !isExpanded}))}>{isExpanded ? '▾ Hide' : '▸ Show'}</Button>}</span>} meta={`Module · ${items.length} instance${items.length === 1 ? '' : 's'}`} actions={<><StatusBadge phase={phase} />{mutable && ready && deployedModels.length > 0 && (!['opencode', 'pipecat'].includes(application.id) || admin) && <Button variant="primary" onClick={() => setCreate({open: true, type: application.id})}>New Instance</Button>}{primary && moduleControls(primaryId, primary, spec, false)}</>}>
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
    <CreateInstanceDialog key={`${create.open}-${create.type ?? 'all'}`} open={create.open} initialType={create.type} editing={create.editing} applications={creatableApps} models={deployedModels} speechModels={pipecatSpeechOptions(modelPayload.models)} instances={allInstances} publicDomain={settingsQuery.data?.publicDomain ?? 'magicstick.example.com'} admin={admin} onClose={() => setCreate({open: false})} onCreated={refresh} />
    {sharingTarget && <InstanceSharingDialog name={sharingTarget} onClose={() => setSharingTarget('')} onSaved={refresh} />}
    {toolPermissionsTarget && <OpenCodeToolPermissionsDialog name={toolPermissionsTarget} onClose={() => setToolPermissionsTarget('')} />}
    <Dialog open={Boolean(credentials)} title={credentials?.title ?? 'Credentials'} description="Sensitive values are shown only on request." onClose={() => setCredentials(null)}><dl className="credential-list">{credentials?.entries.map((entry) => <div key={entry.key}><dt>{entry.key}</dt><dd><code>{entry.value}</code></dd></div>)}</dl></Dialog>
    <ConfirmDialog key={removeTarget} open={Boolean(removeTarget)} title="Remove instance" description={`Remove ${removeTarget}? Its reconciled application resources will be removed by the operator.`} confirmLabel="Remove" busy={removeMutation.isPending} error={removeMutation.error} onClose={() => setRemoveTarget('')} onConfirm={() => removeMutation.mutate(removeTarget)} />
    <ConfirmDialog open={Boolean(stopTarget)} title="Stop OpenCode" description="This closes active streams and terminals. The workspace files and saved sessions are retained." confirmLabel="Stop" busy={powerMutation.isPending} error={powerMutation.error} onClose={() => setStopTarget(undefined)} onConfirm={() => {if (stopTarget) powerMutation.mutate({...stopTarget, enabled: false});}} />
  </div>;
};
