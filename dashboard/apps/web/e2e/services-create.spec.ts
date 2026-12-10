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
