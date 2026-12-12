import {describe, expect, it} from 'vitest';
import {initialInstanceDraft, instanceCreatePayload, instanceHasCredentials, instanceHost, instanceModelRequired, instanceStorageDefault, switchInstanceDraftApplication} from '@magicstick/dashboard-core';

it('keeps common choices when switching applications without carrying access grants across OpenCode', () => {
  const pi = {...initialInstanceDraft('pi-coding', 'old-model'), name: 'project', role: 'viewer', storage: '12Gi',
    authentication: 'none', sharing: {mode: 'selected' as const, groups: ['fixture-group']}};
  const workspace = switchInstanceDraftApplication(pi, 'opencode', 'default-model');
  expect(workspace).toMatchObject({type: 'opencode', name: 'project', role: 'viewer', storage: '5Gi',
    model: '', authentication: 'sso', exposure: 'local', sharing: {mode: 'selected', users: [], groups: []}});
  const sharedWorkspace = {...workspace, sharing: {mode: 'selected' as const, users: ['fixture-user'], groups: []}};
  expect(switchInstanceDraftApplication(sharedWorkspace, 'opencode', 'default-model')).toBe(sharedWorkspace);
  expect(switchInstanceDraftApplication(sharedWorkspace, 'pi-coding', 'default-model')).toMatchObject({
    type: 'pi-coding', name: 'project', role: 'viewer', model: 'default-model',
    authentication: 'sso', exposure: 'localAndPublic', sharing: {mode: 'all', users: [], groups: []},
  });
  expect(switchInstanceDraftApplication(pi, 'hermes', 'default-model')).toMatchObject({
    type: 'hermes', name: 'project', role: 'viewer', model: 'old-model', storage: '10Gi', authentication: 'none',
  });
});

describe('shared create-instance payload', () => {
  it('derives <instance-name>.<instance-type>.<domain> hostnames', () => {
    expect(instanceHost('hermes', 'default', 'example.com')).toBe('default.hermes.example.com');
    expect(instanceHost('hermes', 'hermes-team', '.example.com.')).toBe('team.hermes.example.com');
    expect(instanceHost('pi-coding', 'My Space', 'example.com')).toBe('my-space.pi-coding.example.com');
    expect(instanceHost('hermes', `a${'-'.repeat(100_000)}`, 'example.com')).toBe('a.hermes.example.com');
  });

  it('starts every application from the same defaults in the browser and the terminal', () => {
    expect(initialInstanceDraft('openclaw', 'qwen')).toMatchObject({type: 'openclaw', name: 'default', model: 'qwen', storage: '20Gi', authentication: 'sso', role: 'user', exposure: 'localAndPublic', sharing: {mode: 'all'}});
    expect(instanceStorageDefault('hermes')).toBe('10Gi');
    expect(instanceStorageDefault('unknown')).toBe('5Gi');
    expect(instanceModelRequired('hermes')).toBe(true);
    expect(instanceHasCredentials('paperclip')).toBe(true);
    expect(instanceHasCredentials('hermes')).toBe(false);
  });

  it('builds the simple workspace applications', () => {
    expect(instanceCreatePayload(initialInstanceDraft('hermes', 'qwen'), 'example.com')).toEqual({
      name: 'default', enabled: true, namespace: 'ai', model: 'qwen',
      access: {authentication: 'sso', role: 'user', exposure: 'localAndPublic'},
      storage: {size: '10Gi'}, ingress: {enabled: false, host: 'default.hermes.example.com'},
    });
    const shared = instanceCreatePayload({...initialInstanceDraft('openclaw', 'qwen'), sharing: {mode: 'selected', users: ['u1'], groups: []}}, '');
    expect(shared.access).toEqual({authentication: 'sso', role: 'user', exposure: 'localAndPublic', sharing: {mode: 'selected', users: ['u1'], groups: []}});
    expect(shared.ingress).toEqual({enabled: false, host: 'default.openclaw.magicstick.example.com'});
  });

  it('builds Paperclip and Odysseus with their own values only', () => {
    const paperclip = instanceCreatePayload({...initialInstanceDraft('paperclip', 'openai/qwen'), maxConcurrentAgents: 40, hermesEnabled: true, hermesInstanceRef: 'hermes-default'}, 'example.com');
    expect(paperclip).toMatchObject({
      storage: {size: '5Gi'}, database: {managed: {storageSize: '10Gi'}}, admin: {email: 'admin@example.com', name: 'Admin'},
      agentExecution: {defaultModel: 'litellm/qwen', maxConcurrentAgents: 10, openCode: {enabled: true}, openClaw: {enabled: false, instanceRef: ''}, hermes: {enabled: true, instanceRef: 'hermes-default'}},
    });
    expect(instanceCreatePayload(initialInstanceDraft('odysseus', 'qwen'), 'example.com')).toMatchObject({
      storage: {size: '20Gi'}, chroma: {storage: {size: '5Gi'}}, searxng: {storage: {size: '1Gi'}}, ntfy: {storage: {size: '1Gi'}},
    });
  });

  it('creates a local SSO OpenCode workspace with the exact model and standard sharing modes', () => {
    const workspace = initialInstanceDraft('opencode', 'catalog/precise.model');
    expect(instanceHost('opencode', 'opencode-team', 'device.magicstick.local')).toBe('team.code.device.magicstick.local');
    expect(instanceCreatePayload({...workspace, sharing: {mode: 'selected', users: ['fixture']}}, 'example.com')).toEqual({
      name: 'default', namespace: 'ai', enabled: true, model: 'catalog/precise.model', storage: {size: '5Gi'},
      access: {authentication: 'sso', role: 'user', exposure: 'local', sharing: {mode: 'selected', users: ['fixture']}},
    });
    expect(() => instanceCreatePayload({...workspace, exposure: 'localAndPublic'}, '')).toThrow('local SSO');
    expect(() => instanceCreatePayload({...workspace, authentication: 'none'}, '')).toThrow('local SSO');
    for (const sharing of [{mode: 'all'}, {mode: 'selected', groups: ['fixture']}] as const) {
      expect(instanceCreatePayload({...workspace, role: 'operator', sharing: {...sharing, groups: [...(sharing.groups ?? [])]}}, '')).toMatchObject({
        access: {authentication: 'sso', role: 'operator', exposure: 'local', sharing},
      });
    }
    expect(() => instanceCreatePayload({...workspace, model: ''}, '')).toThrow('chat model');
  });

  it('rejects incomplete drafts before anything is sent', () => {
    expect(() => instanceCreatePayload({...initialInstanceDraft('hermes', 'qwen'), name: 'Bad Name'}, 'example.com')).toThrow('lowercase');
    expect(() => instanceCreatePayload({...initialInstanceDraft('hermes', 'qwen'), name: `a${'-'.repeat(100_000)}!`}, 'example.com')).toThrow('lowercase');
    expect(instanceCreatePayload({...initialInstanceDraft('hermes', 'qwen'), name: 'a-b'}, 'example.com')).toMatchObject({name: 'a-b'});
    expect(() => instanceCreatePayload(initialInstanceDraft('hermes', ''), 'example.com')).toThrow('chat model');
    expect(() => instanceCreatePayload({...initialInstanceDraft('paperclip', 'qwen'), openClawEnabled: true}, 'example.com')).toThrow('OpenClaw');
    expect(() => instanceCreatePayload({...initialInstanceDraft('paperclip', 'qwen'), hermesEnabled: true}, 'example.com')).toThrow('Hermes');
  });
});

it('keeps speech choices scoped to the Pipecat instance and requires SSO', () => {
  const draft = initialInstanceDraft('pipecat', 'local-chat');
  const speech = {...draft.speech, sttService: 'stt:8000', sttModel: 'test', ttsService: 'tts:8000', voice: 'test'};
  const sharing = {mode: 'selected' as const, groups: ['fixture']};
  expect(instanceCreatePayload({...draft, speech, sharing}, '')).toEqual({
    name: 'default', namespace: 'ai', enabled: true, model: 'local-chat', ...speech,
    access: {authentication: 'sso', role: 'user', exposure: draft.exposure, sharing},
  });
  expect(() => instanceCreatePayload({...draft, authentication: 'none'}, '')).toThrow('SSO');
  expect(instanceCreatePayload(switchInstanceDraftApplication({...draft, speech}, 'hermes', 'chat'), '')).not.toHaveProperty('voice');
});
