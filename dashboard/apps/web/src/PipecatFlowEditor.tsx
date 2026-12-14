import {useEffect, useRef, useState} from 'react';
import type {PipecatFlow, PipecatProgram} from '@magicstick/dashboard-contracts';
import {api} from './api';
import {Button} from './components';

type Draft = {text: string; valid: boolean; changed: boolean};

// Keep the full editor on its own SSO origin. Only this top-level dashboard
// and its explicit Save action can mutate the instance. Never forward a token.
export function PipecatFlowEditor({name}: {name: string}) {
  if (window !== window.top || !/^[a-z0-9]([-a-z0-9]{0,43}[a-z0-9])?$/.test(name)) {
    return <p role="alert">Open the editor from a Pipecat instance.</p>;
  }
  // Only set a DNS label, never parse the query as a URL or authority.
  const target = new URL(location.origin);
  const hostname = name + '.pipecat.' + location.hostname;
  target.protocol = 'https:';
  target.hostname = hostname;
  if (target.protocol !== 'https:' || target.hostname !== hostname) {
    return <p role="alert">Open the editor from the dashboard hostname.</p>;
  }
  return <InstanceEditor key={name} name={name} origin={target.origin} />;
}

function InstanceEditor({name, origin}: {name: string; origin: string}) {
  const frame = useRef<HTMLIFrameElement>(null);
  const channel = useRef<MessagePort | null>(null);
  const saved = useRef<PipecatFlow | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [draft, setDraft] = useState<Draft>();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [waiting, setWaiting] = useState(false);
  const [tab, setTab] = useState<'graph' | 'handlers' | 'variables'>('graph');
  const [program, setProgram] = useState<PipecatProgram>({handlers:'', variables:'{}'});
  const [example, setExample] = useState('');
  const programChanged = program.handlers !== (saved.current?.handlers ?? '') ||
    program.variables !== (saved.current?.variables ?? '{}');
  const dirty = programChanged || Boolean(draft?.changed);
  const [checked, setChecked] = useState('');
  const fingerprint = JSON.stringify([draft?.text, program]);
  const checkMatches = checked === fingerprint;
  const invalidVariables = (() => {
    try {
      const value = JSON.parse(program.variables);
      return !value || Array.isArray(value) || typeof value !== 'object';
    } catch { return true; }
  })();
  const canCheck = !!draft?.valid && !invalidVariables && !busy;

  useEffect(() => {
    let active = true;
    api.pipecatFlow('pipecat-' + name).then(state => {
      if (!state?.revision || typeof state.flow !== 'string') throw new Error('Sign in to the dashboard and reload.');
      if (active) {
        saved.current = state;
        setProgram({handlers: state.handlers ?? '', variables: state.variables ?? '{}'});
        setLoaded(true);
      }
    }).catch(reason => { if (active) setError(reason.message); });
    return () => {active = false;};
  }, [name]);

  useEffect(() => {
    if (!loaded) return;
    const timer = setTimeout(() => setWaiting(true), 12000);
    function connect(event: MessageEvent) {
      const child = frame.current?.contentWindow;
      if (!saved.current || !child || event.source !== child || event.origin !== origin || event.data !== 'pipecat:ready') return;
      setDraft(undefined);
      channel.current?.close();
      const {port1, port2} = new MessageChannel();
      channel.current = port1;
      port1.onmessage = ({data}) => {
        if (data?.type === 'error') {
          setError('The saved flow cannot be opened. Check Flow YAML in Edit Pipecat.');
          return;
        }
        if (data?.type === 'program' && typeof data.handlers === 'string' && typeof data.variables === 'string') {
          setProgram({handlers:data.handlers, variables:data.variables});
          setExample(typeof data.example === 'string' ? data.example : '');
          setError('');
          setMessage('');
          setChecked('');
          return;
        }
        if (data?.type !== 'draft' || typeof data.text !== 'string') return;
        clearTimeout(timer);
        setWaiting(false);
        setDraft({text: data.text, valid: data.valid === true, changed: data.changed === true});
      };
      child.postMessage({type: 'pipecat:open', flow: saved.current.flow}, origin, [port2]);
    }
    window.addEventListener('message', connect);
    return () => {
      clearTimeout(timer);
      window.removeEventListener('message', connect);
      channel.current?.close();
    };
  }, [origin, loaded]);

  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => {event.preventDefault(); event.returnValue = true;};
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [dirty]);

  async function submit(checkOnly: boolean) {
    if (!saved.current || !draft || !canCheck || (!checkOnly && !dirty)) return;
    setBusy(true);
    setError('');
    setMessage('');
    setChecked(fingerprint);
    try {
      const revision = saved.current.revision;
      if (checkOnly) {
        const response = await api.checkPipecatFlow('pipecat-' + name, draft.text, revision, program);
        if (!response?.valid) throw new Error('Could not verify this draft.');
        setMessage('Graph, Python syntax and references checked. Nothing saved.');
        return;
      }
      const result = await api.savePipecatFlow('pipecat-' + name, draft.text, revision,
        programChanged || saved.current.handlers !== undefined ? program : undefined);
      if (!result?.revision || !result.flow ||
          (result.handlers ?? '') !== program.handlers || (result.variables ?? '{}') !== program.variables) {
        throw new Error('Save not confirmed. Export your draft and reload.');
      }
      saved.current = result;
      channel.current?.postMessage({type: 'saved', flow: result.flow});
      setMessage('Saved. Wait for the instance to be Ready before reconnecting.');
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not verify the draft.');
    } finally {setBusy(false);}
  }

  return <main className="pipecat-editor">
    <header>
      <a href="/#/services">Services</a>
      <strong>Flows Editor · {name}</strong>
      <Button disabled={!canCheck} onClick={() => submit(true)}>Check</Button>
      <Button variant="primary" disabled={!canCheck || !dirty} onClick={() => submit(false)}>
        {busy ? 'Working…' : 'Save to instance'}
      </Button>
    </header>
    <div className="flow-tools">
      <div role="group" aria-label="Flow workspace">
        {(['graph','handlers','variables'] as const).map(key =>
          <Button key={key} aria-pressed={tab === key} onClick={() => setTab(key)}>
            {{graph:'Flow',handlers:'Python · handlers.py',variables:'Variables'}[key]}
          </Button>)}
      </div>
      <small>Saving may interrupt calls.{example && ' Demo only · no external actions.'}</small>
    </div>
    {error && (!checked || checkMatches) ? <p role="alert">{error}</p> :
      <p role="status">{!draft ? 'Loading instance flow…' :
      invalidVariables ? 'Variables must be a JSON object.' :
      !draft.valid ? 'Fix the flow errors before saving.' :
      checkMatches && message ? message : dirty ? 'Unsaved changes' : 'Instance flow loaded'}</p>}
    {waiting && !draft && <p>Editor not connected. <a href={origin} target="_blank" rel="noopener noreferrer">Open Pipecat</a> to check access, then reload this tab.</p>}
    {loaded && tab !== 'graph' && <section className="flow-code">
      <label htmlFor="flow-program">{tab === 'handlers' ? 'handlers.py' : 'Initial variables · JSON'}</label>
      <small id="flow-help">{tab === 'handlers'
        ? 'Use def tool(state, value: str) or def action_name(state, action: dict). Return JSON data. Isolated Python: no imports, files or network.'
        : 'A fresh copy is used for each call. Reference a value in your prompts with {{ name }}.'} Do not enter secrets.</small>
      <textarea key={tab} id="flow-program" aria-describedby="flow-help" readOnly={busy} spellCheck={false}
        autoComplete="off" autoCapitalize="none" autoCorrect="off" wrap="off"
        placeholder={tab === 'handlers' ? 'def greet(state, name: str):\n    state["name"] = name\n    return {"greeting": "Hello " + name}' : '{"name":"Alex"}'}
        value={program[tab]} onChange={event => {
          setProgram({...program, [tab]: event.target.value});
          setMessage('');
        }} />
    </section>}
    {loaded && <iframe hidden={tab !== 'graph'} ref={frame} title="Pipecat flow canvas" src={origin + '/editor/'} referrerPolicy="no-referrer" />}
  </main>;
}
