import {test, expect} from '@playwright/test';
import {resolve, sep} from 'node:path';

const host = 'https://example.local';
const editor = 'https://desk.pipecat.example.local';
const url = host + '/?pipecat-flow=desk';
const path = host + '/api/instances/pipecat-desk/pipecat-flow';
const flow = (text: string) => JSON.stringify({initial_node: 'welcome', nodes: {
  welcome: {role_message:"You are a helpful local voice assistant. Answer briefly in the user's language.",
    task_messages: [{role: 'developer', content: text}]},
}});

test.beforeEach(async ({page, baseURL}) => {
  await page.route(host + '/**', async route => {
    const src = new URL(route.request().url());
    const response = await route.fetch({url: baseURL + src.pathname});
    await route.fulfill({response});
  });
});

test('instance editor requires an explicit save and preserves a conflicting draft', async ({page}) => {
  const writes: unknown[] = [];
  await page.route(path, route => {
    const req = route.request();
    if (req.method() === 'GET') return route.fulfill({json: {flow: flow('First'), revision: 'v1'}});
    expect(req.method()).toBe('PUT');
    expect(req.headers()['x-magicstick-csrf']).toBe('dashboard');
    writes.push(req.postDataJSON());
    return writes.length === 1 ? route.fulfill({json: {flow: flow('Second'), revision: 'v2'}})
      : route.fulfill({status: 409, json: {error: 'The instance changed.'}});
  });
  await page.route(editor + '/editor/', route => route.fulfill({contentType: 'text/html', body: `
    <input aria-label="Task"><script>
    addEventListener("message", event => {
      const field = document.querySelector("input"), port = event.ports[0];
      let initial = event.data.flow;
      field.value = JSON.parse(initial).nodes.welcome.task_messages[0].content;
      field.oninput = () => {
        const updated = JSON.parse(initial);
        updated.nodes.welcome.task_messages[0].content = field.value;
        const text = JSON.stringify(updated);
        port.postMessage({type:'draft', text, changed:text !== initial, valid:!!field.value});
      };
      port.onmessage = ({data}) => { initial = data.flow; field.oninput() };
      field.oninput();
    });
    parent.postMessage("pipecat:ready","https://example.local");
    </script>`}));
  await page.goto(url);
  const input = page.frameLocator('iframe').getByRole('textbox');
  const save = page.getByRole('button', {name:'Save to instance'});
  await expect(input).toHaveValue('First');
  await expect(save).toBeDisabled();
  await input.fill('Second');
  await expect(save).toBeEnabled();
  await input.fill('');
  await expect(save).toBeDisabled();
  await input.fill('First');
  await expect(save).toBeDisabled();
  await input.fill('Second');
  await expect(save).toBeEnabled();
  expect(writes).toEqual([]);
  await save.click();
  await expect(page.getByRole('status')).toContainText('Saved.');
  await expect(save).toBeDisabled();
  await input.fill('Third');
  await save.click();
  await expect(page.getByRole('alert')).toContainText('The instance changed');
  await expect(input).toHaveValue('Third');
  expect(writes).toEqual([{flow: flow('Second'), expectedRevision: 'v1'}, {flow: flow('Third'), expectedRevision: 'v2'}]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

test('only an instance label can open the editor', async ({page}) => {
  const requests: string[] = [];
  await page.route('**/api/instances/**', route => {
    requests.push(route.request().url());
    return route.abort();
  });
  for (const value of ['desk.example.local', '-desk', 'x'.repeat(46)]) {
    await page.goto(host + '/?pipecat-flow=' + encodeURIComponent(value));
    await expect(page.getByRole('alert')).toContainText('Open the editor from a Pipecat instance');
    await expect(page.locator('iframe')).toHaveCount(0);
    await expect(page.getByRole('link', {name:'Open Pipecat'})).toHaveCount(0);
  }
  expect(requests).toEqual([]);
});

test('the editor and its fallback link use the same Pipecat origin', async ({page}) => {
  await page.clock.install();
  await page.route(path, route => route.fulfill({json: {flow:'', revision:'v1'}}));
  await page.route(editor + '/editor/', route => route.fulfill({contentType:'text/html', body:'Waiting'}));
  await page.goto(url);
  await expect(page.locator('iframe')).toHaveAttribute('src', editor + '/editor/');
  await page.clock.fastForward(13000);
  await expect(page.getByRole('link', {name:'Open Pipecat'})).toHaveAttribute('href', editor);
});

test('denied access never mounts the editor', async ({page}) => {
  await page.route(path, route => route.fulfill({status:403, json:{error:'Administrator required'}}));
  await page.goto(url);
  await expect(page.getByRole('alert')).toContainText('Administrator required');
  await expect(page.locator('iframe')).toHaveCount(0);
});

// Supply the static/ directory from the built Pipecat image for a real
// two-origin smoke test. The regular dashboard-only job has no editor assets.
const assets = process.env.PIPECAT_EDITOR_DIR;
if (assets) test('pinned editor opens the example, updates the actual graph and reloads the saved node', async ({page}) => {
  let state = {revision:'v1', flow:''};
  await page.route(path, route => {
    if (route.request().method() === 'PUT') {
      const body = route.request().postDataJSON();
      expect(body.expectedRevision).toEqual('v1');
      expect(body.flow).toContain('Greet the caller in German');
      expect(body.flow).toContain('You are a helpful local voice assistant.');
      state = {revision:'v2', flow:flow('Greet the caller in German')};
    }
    return route.fulfill({json:state});
  });
  await page.route(editor + '/**', route => {
    const url = new URL(route.request().url());
    const file = resolve(assets, '.' + decodeURIComponent(url.pathname) + (url.pathname.endsWith('/') ? 'index.html' : ''));
    if (!file.startsWith(resolve(assets) + sep)) return route.abort();
    return route.fulfill({path:file});
  });
  await page.goto(url);
  const frame = page.frameLocator('iframe');
  const save = page.getByRole('button', {name:'Save to instance'});
  const node = frame.locator('.react-flow__node[data-id="welcome"]');
  await expect(page.getByRole('status')).toHaveText('Instance flow loaded');
  await expect(save).toBeDisabled();
  await node.click();
  await frame.getByText('Messages', {exact:true}).click();
  const message = frame.getByPlaceholder('Message content');
  await expect(message).toHaveValue('Welcome the caller and ask how you can help.');
  await message.fill('Greet the caller in German');
  await expect(save).toBeEnabled();
  await save.click();
  await expect(page.getByRole('status')).toContainText('Saved.');
  await page.reload();
  await node.click();
  await frame.getByText('Messages', {exact:true}).click();
  await expect(message).toHaveValue('Greet the caller in German');
  await expect(save).toBeDisabled();
});

if (assets) test('Food Ordering loads handlers and variables and saves one complete draft', async ({page, isMobile}) => {
  let state = {revision:'v1', flow:'', handlers:'', variables:'{}'};
  let checks = 0;
  await page.route(path + '/check', route => {
    expect(route.request().method()).toBe('POST');
    expect(route.request().postDataJSON().handlers).toContain('select_pizza_order');
    checks++;
    return route.fulfill({json: {valid:true}});
  });
  await page.route(path, route => {
    if (route.request().method() === 'PUT') {
      const {flow, handlers, variables, expectedRevision} = route.request().postDataJSON();
      expect(expectedRevision).toEqual('v1');
      expect(flow).toContain('select_pizza_order');
      state = {revision:'v2', flow, handlers, variables};
    }
    return route.fulfill({json:state});
  });
  await page.route(editor + '/**', route => {
    const url = new URL(route.request().url());
    const file = resolve(assets, '.' + decodeURIComponent(url.pathname) + (url.pathname.endsWith('/') ? 'index.html' : ''));
    return file.startsWith(resolve(assets) + sep) ? route.fulfill({path:file}) : route.abort();
  });
  await page.goto(url);
  const frame = page.frameLocator('iframe');
  const save = page.getByRole('button', {name:'Save to instance'});
  const python = page.getByRole('button', {name:/Python/});
  const vars = page.getByRole('button', {name:'Variables'});
  const field = page.locator('#flow-program');
  await expect(page.getByRole('status')).toHaveText('Instance flow loaded');
  await frame.getByRole('button', {name:isMobile ? 'More' : 'Load Example', exact:true}).click();
  await frame.getByRole('menuitem', {name:'Food Ordering'}).click();
  await expect(save).toBeEnabled();
  await python.click();
  await expect(field).toHaveValue(/def select_pizza_order/);
  const code = (await field.inputValue()).replace('"large": 20', '"large": 23');
  expect(code).toContain('"large": 23');
  await field.fill(code);
  await vars.click();
  await expect(field).toHaveValue(/Magic Pizza Demo/);
  const variables = (await field.inputValue()).replace('Magic Pizza Demo', 'Local Pizza');
  await field.fill('{');
  await expect(save).toBeDisabled();
  await field.fill(variables);
  await page.getByRole('button', {name:'Check',exact:true}).click();
  await expect(page.getByRole('status')).toContainText('Nothing saved');
  expect(checks).toEqual(1);
  expect(state.revision).toEqual('v1');
  await save.click();
  await expect(page.getByRole('status')).toContainText('Saved.');
  await expect(save).toBeDisabled();
  await page.reload();
  await expect(page.getByRole('status')).toHaveText('Instance flow loaded');
  await expect(frame.locator('.react-flow__node[data-id="choose_pizza"]')).toBeVisible();
  await python.click();
  await expect(field).toHaveValue(code);
  await vars.click();
  await expect(field).toHaveValue(variables);
  await expect(save).toBeDisabled();
});
