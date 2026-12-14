import {expect, test} from '@playwright/test';

test('creates and edits OpenCode using common sharing choices while keeping local SSO', async ({page}) => {
  const writes: Array<{path: string; body: unknown}> = [];
  const directoryReads: string[] = [];
  const instance = 'opencode-shared-layout';
  const groupPolicy = {mode: 'selected', users: ['fixture-user'], groups: ['fixture-group']};
  const rolePolicy = {mode: 'all', users: [], groups: []};
  let created = false;
  let savedSharing = groupPolicy;
  const toolPermissions = {name: instance, uid: 'workspace-uid', revision: '8', managed: true,
    permissions: {inspect: 'ask', edit: 'deny'}, canEdit: false, canDelegate: true, canSearchManagers: true,
    managers: [], eligibleManagers: []};
  const ready = {enabled: true, activationMode: 'moduleactivation', status: {phase: 'Ready'}};
  const modules = {
    modules: {'pi-coding': ready, opencode: ready, litellm: ready, 'model-catalog': ready,
      hermes: {enabled: false, status: {phase: 'Disabled'}}},
    catalogJson: {
      applications: {
        'pi-coding': {displayName: 'Pi Coding Agent', requiredModules: ['pi-coding', 'litellm', 'model-catalog']},
        opencode: {displayName: 'OpenCode', requiredModules: ['opencode', 'litellm', 'model-catalog']},
        hermes: {displayName: 'Hermes', requiredModules: ['hermes']},
      },
      modules: {
        'pi-coding': {displayName: 'Pi Coding Agent', group: 'apps'},
        opencode: {displayName: 'OpenCode', group: 'apps'},
        hermes: {displayName: 'Hermes', group: 'apps'},
        litellm: {displayName: 'LiteLLM', group: 'runtime'},
        'model-catalog': {displayName: 'Model Catalog', group: 'runtime'},
      },
    },
  };
  await page.route('**/api/**', async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;
    let response: unknown = {};
    if (path === `/api/instances/${instance}/tool-permissions`) {
      if (request.method() === 'GET') return route.fulfill({json: toolPermissions});
      expect(request.method()).toBe('PUT');
      const body = request.postDataJSON();
      writes.push({path, body});
      return route.fulfill({json: {...toolPermissions, revision: '9', managers: body.managers,
        eligibleManagers: [{id: 'fixture-user', name: 'Workspace User'}]}});
    }
    if (request.method() !== 'GET') {
      writes.push({path, body: request.postDataJSON()});
      if (path === '/api/instances/opencode') created = true;
      else if (path === `/api/instances/${instance}/access`) savedSharing = request.postDataJSON().sharing;
      else throw new Error('Unexpected request: ' + path);
    } else if (path === '/api/session') response = {
      authenticated: true, subject: 'fixture-admin', username: 'example-admin', roles: ['magicstick-admin'],
      identityManagementAvailable: true, identityManagementMode: 'keycloak', csrfToken: 'synthetic-csrf',
    };
    else if (path === '/api/modules') response = modules;
    else if (path === '/api/models') response = {models: [{id: 'catalog/coding.v1', type: 'chat'}, {id: 'fixture-embedding', type: 'embedding'}]};
    else if (path === '/api/instances') response = {instances: created ? {opencode: [{
      metadata: {name: instance, resourceVersion: '7'},
      spec: {application: 'opencode', targetNamespace: 'ai', access: {authentication: 'sso', role: 'viewer', exposure: 'local', sharing: savedSharing}},
      status: {phase: 'Ready'},
    }]} : {}};
    else if (path === `/api/instances/${instance}/access`) response = {
      name: instance, revision: '7', sharing: savedSharing, authentication: 'sso', guardReady: true, sharedWorkspace: true,
    };
    else if (path === '/api/settings') response = {publicDomain: 'example.com', mdnsDomain: 'example.local'};
    else if (path === '/api/status') response = {httpRoutes: [], hardwareOperators: {}};
    else if (path === '/api/instance-principals') {
      const kind = url.searchParams.get('kind') ?? '';
      directoryReads.push(kind);
      response = {kind, items: kind === 'groups' ? [{id: 'fixture-group', name: '/Workspace Team'}]
        : [{id: 'fixture-user', name: 'Workspace User'}], next: null};
    }
    await route.fulfill({status: 200, json: response});
  });

  await page.goto('/#/services');
  await page.getByRole('button', {name: 'Create Instance', exact: true}).click();
  const dialog = page.getByRole('dialog', {name: 'Create Instance'});
  const field = (name: string) => dialog.getByRole(name === 'Name' || name === 'Storage' ? 'textbox' : 'combobox', {name, exact: true});
  const access = field('Access');
  const exposure = field('Exposure');
  const sharing = field('Visible and accessible to');
  const directory = field('Search directory');
  await expect(dialog.getByRole('option', {name: 'Hermes · unavailable'})).toHaveJSProperty('disabled', true);
  await field('Application').selectOption('pi-coding');
  await expect(access).toBeEnabled();
  await expect(exposure).toBeEnabled();
  await expect(sharing).toBeEnabled();
  await sharing.selectOption('selected');
  await expect(directory).toBeEnabled();
  await access.selectOption('none');
  await field('Name').fill('shared-layout');

  await field('Application').selectOption('opencode');
  await expect(field('Name')).toHaveValue('shared-layout');
  await expect(field('Model')).toHaveValue('');
  await expect(field('Model').locator('option[value="fixture-embedding"]')).toHaveCount(0);
  await expect(access).toBeDisabled();
  await expect(access).toHaveValue('sso');
  await expect(exposure).toBeDisabled();
  await expect(exposure).toHaveValue('local');
  await expect(exposure).toHaveAccessibleDescription(/only available on the local network/);
  await expect(sharing).toBeEnabled();
  await expect(sharing).toHaveValue('selected');
  await expect(directory).toBeEnabled();
  await expect(directory).toHaveValue('users');
  await expect(dialog.getByText(/Everyone with access shares this workspace/)).toBeVisible();
  await sharing.selectOption('all');
  await expect(directory).toHaveCount(0);
  await expect(dialog.getByRole('button', {name: 'Create OpenCode'})).toBeDisabled();
  await dialog.getByRole('button', {name: 'Cancel', exact: true}).click();
  await expect(dialog).toHaveCount(0);
  expect(writes).toEqual([]);

  const card = page.locator('.service-application').filter({has: page.getByRole('heading', {name: /^OpenCode\b/})});
  await card.getByRole('button', {name: 'New Instance'}).click();
  await expect(field('Application')).toHaveValue('opencode');
  await expect(access).toBeDisabled();
  await expect(directory).toBeEnabled();
  await expect(dialog.locator('details')).not.toHaveAttribute('open', '');
  await field('Name').fill('shared-layout');
  await field('Name').press('Tab');
  await expect(field('Model')).toBeFocused();
  await field('Model').selectOption('catalog/coding.v1');
  await field('Minimum Role').selectOption('viewer');
  await dialog.getByRole('button', {name: '+ Workspace User', exact: true}).click();
  await directory.selectOption('groups');
  await dialog.getByRole('button', {name: '+ /Workspace Team', exact: true}).click();
  await dialog.getByText('Configure', {exact: true}).click();
  await field('Storage').fill('12Gi');
  expect(await dialog.evaluate((node) => node.scrollWidth <= node.clientWidth)).toBe(true);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);

  await dialog.getByRole('button', {name: 'Create OpenCode'}).click();
  await expect(dialog).toHaveCount(0);
  expect(directoryReads.length).toBeGreaterThan(0);
  expect(new Set(directoryReads)).toEqual(new Set(['users', 'groups']));
  await card.getByRole('button', {name: /Show/}).click();
  await card.getByRole('button', {name: 'Sharing', exact: true}).click();
  const editor = page.getByRole('dialog', {name: `Sharing · ${instance}`});
  await expect(editor.getByText(/Everyone with access shares this workspace/)).toBeVisible();
  await editor.getByRole('combobox', {name: 'Visible and accessible to'}).selectOption('all');
  await expect(editor.getByRole('button', {name: 'Save sharing'})).toBeDisabled();
  await editor.getByRole('checkbox', {name: /I confirm who/}).check();
  await editor.getByRole('button', {name: 'Save sharing'}).click();
  await expect(editor).toHaveCount(0);
  expect(writes).toEqual([{path: '/api/instances/opencode', body: {
    name: 'shared-layout', enabled: true, namespace: 'ai', model: 'catalog/coding.v1', storage: {size: '12Gi'},
    access: {authentication: 'sso', role: 'viewer', exposure: 'local',
      sharing: groupPolicy},
  }}, {path: `/api/instances/${instance}/access`, body: {sharing: rolePolicy, expectedRevision: '7'}}]);

  await card.getByRole('button', {name: 'Tool permissions', exact: true}).click();
  const tools = page.getByRole('dialog', {name: 'Tool permissions'});
  await expect(tools.getByRole('combobox', {name: 'Create and edit project files'})).toBeDisabled();
  await tools.getByRole('textbox', {name: 'Find a workspace user'}).fill('Workspace User');
  await tools.getByRole('button', {name: 'Search users', exact: true}).click();
  await tools.getByRole('button', {name: '+ Workspace User', exact: true}).click();
  await tools.getByRole('button', {name: 'Save managers', exact: true}).click();
  await expect(tools.getByRole('status')).toHaveText('Workspace managers saved.');
  expect(writes[2]).toEqual({path: `/api/instances/${instance}/tool-permissions`, body: {
    uid: 'workspace-uid', expectedRevision: '8', managers: ['fixture-user'],
  }});
});

test('picks separate LiteLLM speech modes and can edit a direct-service Pipecat instance', async ({page}) => {
  const ready = {enabled: true, activationMode: 'moduleactivation', status: {phase: 'Ready'}};
  const modules = {
    modules: {pipecat: ready, litellm: ready, 'model-catalog': ready},
    catalogJson: {
      applications: {pipecat: {displayName: 'Pipecat', requiredModules: ['pipecat', 'litellm', 'model-catalog']}},
      modules: {pipecat: {displayName: 'Pipecat', group: 'apps'}},
    },
  };
  const saved = {model: 'chat', sttService: 'local-stt:8000', sttModel: 'whisper', ttsService: 'local-tts:8001', voice: 'alloy', language: 'de'};
  const writes: unknown[] = [];
  let audioReady = false;
  let gatewayBlocked = false;
  await page.route('**/api/**', async route => {
    const request = route.request();
    const pathname = new URL(request.url()).pathname;
    if (request.method() !== 'GET') {
      expect(pathname).toBe('/api/instances/pipecat');
      writes.push(request.postDataJSON());
      return route.fulfill({json: {}});
    }
    let response: unknown = {};
    if (pathname === '/api/session') response = {authenticated: true, subject: 'fixture-admin', username: 'admin',
      roles: ['magicstick-admin'], csrfToken: 'synthetic-csrf'};
    if (pathname === '/api/modules') response = modules;
    if (pathname === '/api/models') response = {models: [{type: 'chat', id: 'chat', provider: 'litellm',
      speechStatus: gatewayBlocked ? {stt: 'gateway', tts: 'gateway'} : undefined}, ...(audioReady ? [
      {type: 'audio_speech', id: 'ms-audio-tts-123', speechFor: 'chat', provider: 'litellm', voices: ['female-german']},
      {type: 'audio_transcription', id: 'ms-audio-stt-123', speechFor: 'chat', provider: 'litellm'},
      {type: 'audio_transcription', id: 'catalog/stt.v1', provider: 'litellm'},
      {type: 'audio_speech', id: 'catalog/tts.v2', provider: 'litellm'},
      {type: 'realtime', id: 'realtime', provider: 'litellm'},
    ] : [])]};
    if (pathname === '/api/instances') response = {instances: {pipecat: [{
      metadata: {name: 'pipecat-existing', resourceVersion: '17'},
      spec: {application: 'pipecat', enabled: true, values: saved, access: {authentication: 'sso', role: 'user', exposure: 'local'}},
      status: {phase: 'Ready'},
    }]}};
    if (pathname === '/api/settings') response = {publicDomain: 'example.com', mdnsDomain: 'example.local'};
    if (pathname === '/api/status') response = {httpRoutes: [], hardwareOperators: {}};
    return route.fulfill({json: response});
  });
  const open = () => page.getByRole('button', {name: 'Create Instance', exact: true}).click();
  await page.goto('/#/services');
  await open();
  const create = page.getByRole('dialog', {name: 'Create Instance'});
  const choice = (name: string) => create.getByRole('combobox', {name, exact: true});
  const createButton = create.getByRole('button', {name: 'Create Pipecat'});
  await expect(choice('STT source')).toHaveValue('litellm');
  await expect(choice('STT model')).toBeDisabled();
  await expect(choice('TTS model')).toBeDisabled();
  await expect(choice('STT model')).toHaveAccessibleDescription(/Register an STT model/);
  await expect(createButton).toBeDisabled();
  await create.getByRole('button', {name: 'Cancel', exact: true}).click();
  expect(writes).toEqual([]);

  gatewayBlocked = true;
  await page.reload();
  await open();
  await expect(choice('STT model')).toHaveAccessibleDescription(/KubeAI cannot forward/);
  await expect(choice('TTS model')).toBeDisabled();
  await expect(createButton).toBeDisabled();
  await create.getByRole('button', {name: 'Cancel', exact: true}).click();
  gatewayBlocked = false;
  audioReady = true;
  await page.reload();
  await open();
  await expect(choice('Access')).toHaveValue('sso');
  await expect(choice('Access')).toBeDisabled();
  await expect(choice('Model').locator('option[value="catalog/stt.v1"]')).toHaveCount(0);
  await expect(choice('STT model').locator('option')).toHaveText(['Select STT model', 'catalog/stt.v1', 'chat']);
  await expect(choice('TTS model').locator('option')).toHaveText(['Select TTS model', 'catalog/tts.v2', 'chat']);
  await choice('STT model').selectOption('catalog/stt.v1');
  await choice('TTS model').selectOption('catalog/tts.v2');
  await choice('STT model').selectOption({label: 'chat'});
  await choice('TTS model').selectOption({label: 'chat'});
  await expect(choice('STT model')).toHaveValue('ms-audio-stt-123');
  await expect(choice('TTS model')).toHaveValue('ms-audio-tts-123');
  await expect(create.locator('datalist option[value="female-german"]')).toHaveCount(1);
  expect(await create.evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
  await expect(create.getByLabel('STT service', {exact: true})).toHaveCount(0);
  await expect(createButton).toBeDisabled();
  await create.getByRole('combobox', {name: 'Voice', exact: true}).fill('alloy');
  const language = create.getByRole('textbox', {name: 'Language', exact: true});
  await expect(language).toHaveValue('de');
  await language.fill('pl PL');
  await expect(language).toHaveAccessibleDescription(/Enter a language code/);
  await expect(createButton).toBeDisabled();
  await language.fill(' pl ');
  await expect(createButton).toBeEnabled();
  expect(await create.evaluate(node => node.scrollWidth <= node.clientWidth)).toBe(true);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await createButton.click();
  await expect(create).toHaveCount(0);
  expect(writes[0]).toMatchObject({
    model: 'chat', sttService: 'litellm', sttModel: 'ms-audio-stt-123', ttsService: 'litellm',
    ttsModel: 'ms-audio-tts-123', voice: 'alloy', language: 'pl', access: {authentication: 'sso'},
  });

  await page.getByRole('button', {name: /Show/}).click();
  await page.getByRole('button', {name: 'Edit Pipecat', exact: true}).click();
  const edit = page.getByRole('dialog', {name: 'Edit Pipecat'});
  await expect(edit.getByRole('combobox', {name: 'STT source'})).toHaveValue('direct');
  await expect(edit.getByRole('textbox', {name: 'STT service', exact: true})).toHaveValue('local-stt:8000');
  const editLanguage = edit.getByRole('textbox', {name: 'Language', exact: true});
  await expect(editLanguage).toHaveValue('de');
  await editLanguage.fill('pt-BR');
  await edit.getByRole('combobox', {name: 'TTS source'}).selectOption('litellm');
  await expect(edit.getByRole('button', {name: 'Save changes'})).toBeDisabled();
  await edit.getByRole('combobox', {name: 'TTS model', exact: true}).selectOption('catalog/tts.v2');
  await edit.getByRole('button', {name: 'Save changes'}).click();
  await expect(edit).toHaveCount(0);
  expect(writes[1]).toMatchObject({
    name: 'existing', expectedRevision: '17', sttService: 'local-stt:8000', sttModel: 'whisper',
    ttsService: 'litellm', ttsModel: 'catalog/tts.v2', language: 'pt-BR',
  });
});
