import {expect, test} from '@playwright/test';

test('a shared OpenCode workspace manager can grant and revoke agent tools from My applications', async ({page}) => {
  const instance = 'opencode-workspace';
  const writes: unknown[] = [];
  let state = {
    name: instance, uid: 'owned-workspace', revision: '5', managed: true,
    permissions: {inspect: 'ask', edit: 'deny'}, canEdit: true, canDelegate: true,
    managers: ['fixture-member'], eligibleManagers: [{id: 'fixture-member', name: 'Workspace member'}, {id: 'fixture-peer', name: 'Shared peer'}],
  };
  await page.route('**/api/**', async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path === '/api/session') return route.fulfill({json: {
      authenticated: true, subject: 'fixture-member', username: 'Workspace member', roles: ['magicstick-user'],
      csrfToken: 'synthetic-only', identityManagementAvailable: false,
    }});
    if (path === '/api/my-instances') return route.fulfill({json: {items: [{name: instance, application: 'opencode', phase: 'Ready', urls: []}]}});
    if (path === `/api/instances/${instance}/tool-permissions`) {
      if (request.method() === 'GET') return route.fulfill({json: state});
      expect(request.method()).toBe('PUT');
      const body = request.postDataJSON();
      expect(body.expectedRevision).toBe(state.revision);
      expect(body.uid).toBe(state.uid);
      writes.push(body);
      state = {...state, revision: String(Number(state.revision) + 1), permissions: body.permissions ?? state.permissions,
        managers: body.managers ?? state.managers};
      return route.fulfill({json: state});
    }
    return route.fulfill({status: 404, json: {error: 'Unexpected fixture route.'}});
  });
  await page.goto('/');
  await page.getByRole('heading', {name: 'My applications'}).waitFor();
  await page.getByRole('button', {name: 'Tool permissions'}).click();
  const dialog = page.getByRole('dialog', {name: 'Tool permissions'});
  const edits = dialog.getByRole('combobox', {name: 'Create and edit project files'});
  const save = dialog.getByRole('button', {name: 'Save tool rules'});
  await expect(edits).toHaveValue('deny');
  await expect(save).toBeDisabled();
  await edits.selectOption('allow');
  await save.click();
  await expect(dialog.getByRole('status')).toContainText('Tool permissions saved');
  await edits.selectOption('deny');
  await save.click();
  await expect(save).toBeDisabled();
  await dialog.getByRole('checkbox', {name: 'Shared peer'}).check();
  await dialog.getByRole('button', {name: 'Save managers'}).click();
  await expect(dialog.getByRole('status')).toHaveText('Workspace managers saved.');
  expect(writes).toEqual([
    {uid: 'owned-workspace', expectedRevision: '5', permissions: {inspect: 'ask', edit: 'allow'}},
    {uid: 'owned-workspace', expectedRevision: '6', permissions: {inspect: 'ask', edit: 'deny'}},
    {uid: 'owned-workspace', expectedRevision: '7', managers: ['fixture-member', 'fixture-peer']},
  ]);
  expect(await dialog.evaluate((node) => node.scrollWidth <= node.clientWidth)).toBe(true);

  // The next read reflects lost management rights, not a local browser grant.
  state = {...state, revision: '9', canEdit: false, canDelegate: false, managers: [], eligibleManagers: []};
  await dialog.getByRole('button', {name: 'Reload'}).click();
  await expect(edits).toBeDisabled();
  await expect(save).toBeDisabled();
  await expect(dialog.getByRole('checkbox', {name: 'Shared peer'})).toHaveCount(0);
  expect(writes).toHaveLength(3);
});
