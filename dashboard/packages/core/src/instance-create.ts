// Create-instance draft and payload shared by the browser form and the terminal dashboard,
// so both send the same AppInstance values for the same choices.
import type {InstanceSharing, RegisteredModel} from '@magicstick/dashboard-contracts';

export const pipecatSpeechKinds = ['stt', 'tts'] as const;
export type PipecatSpeechKind = typeof pipecatSpeechKinds[number];
export type PipecatSpeechSource = 'litellm' | 'direct';
export type PipecatSpeechOptions = Record<PipecatSpeechKind, string[]> & {
  labels?: Record<string, string>;
  legacy?: Partial<Record<PipecatSpeechKind, Record<string, string>>>;
  voices?: Record<string, string[]>;
  unavailable?: Partial<Record<PipecatSpeechKind, string>>;
};
type PipecatSpeechDraft = {
  sttSource: PipecatSpeechSource; sttService: string; sttModel: string; language: string;
  ttsSource: PipecatSpeechSource; ttsService: string; ttsModel: string; voice: string; flow: string;
};

const speechTypes = {stt: 'audio_transcription', tts: 'audio_speech'} as const;
const speechEndpoints = {stt: '/v1/audio/transcriptions', tts: '/v1/audio/speech'} as const;
export const pipecatLanguageMaxLength = 64;

/** Validate the shape, not the language support of an arbitrary speech provider. */
export const pipecatLanguageProblem = (value: string): string | undefined => {
  const code = value.trim();
  return code.length <= pipecatLanguageMaxLength && /^[A-Za-z][A-Za-z0-9]*(?:[-_][A-Za-z0-9]+)*$/.test(code)
    ? undefined : 'Enter a language code, for example pl or pt-BR.';
};

/** Audio aliases come from the same gateway-backed catalog as the chat picker. */
export const pipecatSpeechOptions = (models: RegisteredModel[] = []): PipecatSpeechOptions => {
  const choices = (kind: PipecatSpeechKind) => [...new Set(models.flatMap((model) =>
    model.provider === 'litellm' && (model.type === speechTypes[kind] ||
      (model.type === 'chat' && model.speechStatus?.[kind] === 'ready' && model.supportedEndpoints?.includes(speechEndpoints[kind])))
      && typeof model.id === 'string'
      && model.id !== 'all-proxy-models' && /^[A-Za-z0-9._:/-]{1,200}$/.test(model.id)
      ? [model.id] : []))].sort();
  const result: PipecatSpeechOptions = {stt: choices('stt'), tts: choices('tts')};
  for (const kind of pipecatSpeechKinds) {
    for (const alias of result[kind]) {
      const row = models.find(m => m.id === alias && m.provider === 'litellm');
      if (!row) continue;
      if (row.speechFor) (result.labels ??= {})[alias] = row.speechFor;
      const previous = row.legacySpeechIds?.[kind];
      if (previous) ((result.legacy ??= {})[kind] ??= {})[previous] = alias;
      if (kind === 'tts' && row.voices?.length) (result.voices ??= {})[alias] = row.voices;
    }
    const reasons = {
      gateway: 'Ollama supports this task but KubeAI cannot forward it.',
      unverified: 'This Ollama version has not been verified for this task.',
      pending: 'Checking the installed model’s speech capabilities.',
      registering: 'The model has no matching LiteLLM route yet.',
      ready: 'The speech endpoint is not yet confirmed.',
      unsupported: 'This model does not offer this speech task.',
    };
    const pending = models.filter(m => m.speechStatus?.[kind] && !result[kind].includes(m.id ?? '') && !result[kind].some(id => result.labels?.[id] === m.id));
    if (pending.length) {
      (result.unavailable ??= {})[kind] = pending.map(m => m.id + ': ' + reasons[m.speechStatus![kind]!]).join(' ');
    }
  }
  return result;
};

export const pipecatSpeechDraft = (values?: Record<string, unknown>, options?: PipecatSpeechOptions): PipecatSpeechDraft => {
  const read = (key: string) => typeof values?.[key] === 'string' ? values[key] as string : '';
  const stt = read('sttService'), tts = read('ttsService');
  const model = (kind: PipecatSpeechKind) => {
    const id = read(kind + 'Model');
    return read(kind + 'Service') === 'litellm' ? options?.legacy?.[kind]?.[id] ?? id : id;
  };
  return {
    sttSource: stt && stt !== 'litellm' ? 'direct' : 'litellm', sttService: stt === 'litellm' ? '' : stt, sttModel: model('stt'),
    ttsSource: tts && tts !== 'litellm' ? 'direct' : 'litellm', ttsService: tts === 'litellm' ? '' : tts, ttsModel: model('tts'),
    language: read('language') || 'de', voice: read('voice'), flow: read('flow'),
  };
};

export const switchPipecatSpeechSource = (draft: PipecatSpeechDraft, kind: PipecatSpeechKind, source: PipecatSpeechSource): PipecatSpeechDraft =>
  draft[`${kind}Source`] === source ? draft : {...draft, [`${kind}Source`]: source, [`${kind}Model`]: ''};

export const pipecatSpeechProblem = (draft: PipecatSpeechDraft, choices?: PipecatSpeechOptions): string | undefined => {
  for (const kind of pipecatSpeechKinds) {
    const model = draft[`${kind}Model`].trim();
    const label = kind.toUpperCase();
    if (draft[`${kind}Source`] === 'litellm') {
      if (!model || (choices && !choices[kind].includes(model))) return `Select an available ${label} model from LiteLLM.`;
    } else {
      const service = draft[`${kind}Service`].trim();
      const port = service.match(/^[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?:([1-9][0-9]{0,4})$/)?.[1];
      if (!port || Number(port) > 65535) return `Enter a local ${label} service and port, for example speech:8000.`;
      if (kind === 'stt' && !model) return 'Enter the STT model for the direct service.';
    }
  }
  return pipecatLanguageProblem(draft.language)
    ?? (draft.voice.trim() ? undefined : 'Enter a voice supported by the selected TTS model or service.');
};

export interface InstanceDraft {
  type: string;
  name: string;
  model: string;
  storage: string;
  authentication: string;
  role: string;
  exposure: string;
  sharing: InstanceSharing;
  adminEmail: string;
  postgresStorage: string;
  maxConcurrentAgents: number;
  openCodeEnabled: boolean;
  openClawEnabled: boolean;
  openClawInstanceRef: string;
  hermesEnabled: boolean;
  hermesInstanceRef: string;
  chromaStorage: string;
  searxngStorage: string;
  ntfyStorage: string;
  speech: PipecatSpeechDraft;
}

const storageDefaults: Record<string, string> = {
  openclaw: '20Gi', hermes: '10Gi', paperclip: '5Gi', odysseus: '20Gi', 'pi-coding': '5Gi', opencode: '5Gi',
};

const isValidInstanceName = (name: string) => {
  if (!name.length) return false;
  for (let index = 0; index < name.length; index += 1) {
    const code = name.charCodeAt(index);
    const isAlphanumeric = (code >= 48 && code <= 57) || (code >= 97 && code <= 122);
    if (!isAlphanumeric && (code !== 45 || index === 0 || index === name.length - 1)) return false;
  }
  return true;
};

export const instanceStorageDefault = (type: string) => storageDefaults[type] ?? '5Gi';
export const openCodeWorkspaceSharingNotice = 'Everyone with access shares this workspace\u2019s files and sessions. The minimum role still applies.';
export const instanceModelRequired = (type: string) => ['openclaw', 'hermes', 'paperclip', 'odysseus', 'pi-coding', 'opencode', 'pipecat'].includes(type);
/** Applications whose stored credentials can be shown on request. */
export const instanceHasCredentials = (type: string) => ['openclaw', 'odysseus', 'paperclip'].includes(type);

export const initialInstanceDraft = (type: string, model = ''): InstanceDraft => ({
  type, name: 'default', model, storage: instanceStorageDefault(type),
  authentication: 'sso', role: 'user', exposure: type === 'opencode' ? 'local' : 'localAndPublic',
  sharing: {mode: type === 'opencode' ? 'selected' : 'all', users: [], groups: []},
  adminEmail: 'admin@example.com', postgresStorage: '10Gi', maxConcurrentAgents: 2,
  openCodeEnabled: true, openClawEnabled: false, openClawInstanceRef: '', hermesEnabled: false, hermesInstanceRef: '',
  speech: pipecatSpeechDraft(),
  chromaStorage: '5Gi', searxngStorage: '1Gi', ntfyStorage: '1Gi',
});

/** Keep common choices without carrying public access, grants or a suggested model into OpenCode. */
export const switchInstanceDraftApplication = (draft: InstanceDraft, type: string, firstModel = ''): InstanceDraft => {
  if (type === draft.type) return draft;
  const next = initialInstanceDraft(type, type === 'opencode' ? '' : firstModel);
  if (type === 'pipecat' || draft.type === 'pipecat') return {...next, name: draft.name};
  if (type !== 'opencode' && draft.type !== 'opencode') return {...draft, type, storage: next.storage};
  return {...draft, type, storage: next.storage, model: next.model, authentication: next.authentication,
    exposure: next.exposure, sharing: next.sharing};
};

const dnsPart = (value: string, fallback: string) => {
  const result: string[] = [];
  for (const character of value.trim().toLowerCase()) {
    const code = character.charCodeAt(0);
    const isAlphanumeric = (code >= 48 && code <= 57) || (code >= 97 && code <= 122);
    if (isAlphanumeric) result.push(character);
    else if (result.length && result[result.length - 1] !== '-') result.push('-');
  }
  if (result[result.length - 1] === '-') result.pop();
  return result.join('') || fallback;
};

/** `<instance-name>.<instance-type>.<domain>`, the hostname contract of application instances. */
export const instanceHost = (type: string, name: string, publicDomain: string) => {
  const cleanType = dnsPart(type, 'instance');
  let cleanName = dnsPart(name, 'default');
  if (cleanName.startsWith(`${cleanType}-`)) cleanName = cleanName.slice(cleanType.length + 1) || 'default';
  const hostnameLabel = cleanType === 'opencode' ? 'code' : cleanType;
  return `${cleanName}.${hostnameLabel}.${publicDomain.replace(/^\.|\.$/g, '')}`;
};

/** The request body for `POST /api/instances/<type>`. Throws a user-readable error for an incomplete draft. */
export const instanceCreatePayload = (draft: InstanceDraft, publicDomain: string): Record<string, unknown> => {
  const {type, model} = draft;
  if (!isValidInstanceName(draft.name)) throw new Error('The name may contain lowercase letters, digits and hyphens, and must start and end with a letter or digit.');
  if (instanceModelRequired(type) && !model) throw new Error('Select a deployed chat model.');
  if (type === 'opencode') {
    if ((draft.name.startsWith('opencode-') ? draft.name.length - 'opencode-'.length : draft.name.length) > 44) throw new Error('Use an instance name of up to 44 characters.');
    if (!/^[1-9][0-9]{0,2}Gi$/.test(draft.storage)) throw new Error('Enter storage in Gi, for example 5Gi.');
    if (draft.authentication !== 'sso' || draft.exposure !== 'local') throw new Error('OpenCode requires local SSO.');
    return {name: draft.name, enabled: true, namespace: 'ai', model, storage: {size: draft.storage},
      access: {authentication: 'sso', role: draft.role, exposure: 'local', sharing: draft.sharing}};
  }
  if (type === 'pipecat') {
    if (draft.authentication !== 'sso') throw new Error('Pipecat requires SSO.');
    const speech = draft.speech;
    const problem = pipecatSpeechProblem(speech);
    if (problem) throw new Error(problem);
    return {name: draft.name, enabled: true, namespace: 'ai', model,
      sttService: speech.sttSource === 'litellm' ? 'litellm' : speech.sttService.trim(),
      sttModel: speech.sttModel.trim(), language: speech.language.trim(),
      ttsService: speech.ttsSource === 'litellm' ? 'litellm' : speech.ttsService.trim(),
      ttsModel: speech.ttsModel.trim(), voice: speech.voice.trim(), flow: speech.flow,
      access: {authentication: 'sso', role: draft.role, exposure: draft.exposure, sharing: draft.sharing}};
  }
  if (type === 'paperclip' && draft.openClawEnabled && !draft.openClawInstanceRef) throw new Error('Select an OpenClaw instance or disable its gateway.');
  if (type === 'paperclip' && draft.hermesEnabled && !draft.hermesInstanceRef) throw new Error('Select a Hermes instance or disable its gateway.');
  const host = instanceHost(type, draft.name, publicDomain || 'magicstick.example.com');
  const base: Record<string, unknown> = {
    name: draft.name, enabled: true, namespace: 'ai', model: model || 'CHANGEME_MODEL',
    access: {authentication: draft.authentication, role: draft.role, exposure: draft.exposure, ...(draft.sharing.mode === 'selected' ? {sharing: draft.sharing} : {})},
  };
  if (type === 'openclaw' || type === 'hermes' || type === 'pi-coding') {
    base.storage = {size: draft.storage};
    base.ingress = {enabled: false, host};
  }
  if (type === 'paperclip') {
    base.storage = {size: draft.storage};
    base.database = {managed: {storageSize: draft.postgresStorage}};
    base.ingress = {enabled: false, host};
    base.admin = {email: draft.adminEmail, name: 'Admin'};
    base.agentExecution = {
      defaultModel: `litellm/${model.replace(/^(litellm|openai)\//, '')}`,
      maxConcurrentAgents: Math.max(1, Math.min(10, Math.trunc(draft.maxConcurrentAgents))),
      openCode: {enabled: draft.openCodeEnabled},
      openClaw: {enabled: draft.openClawEnabled, instanceRef: draft.openClawInstanceRef},
      hermes: {enabled: draft.hermesEnabled, instanceRef: draft.hermesInstanceRef},
    };
  }
  if (type === 'odysseus') {
    base.storage = {size: draft.storage};
    base.chroma = {storage: {size: draft.chromaStorage}};
    base.searxng = {storage: {size: draft.searxngStorage}};
    base.ntfy = {storage: {size: draft.ntfyStorage}};
    base.ingress = {enabled: false, host};
  }
  return base;
};
