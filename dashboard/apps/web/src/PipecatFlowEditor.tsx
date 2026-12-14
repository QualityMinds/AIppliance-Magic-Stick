import {useEffect, useRef, useState} from 'react';
import type {PipecatFlow} from '@magicstick/dashboard-contracts';
import {api} from './api';
import {Button} from './components';

type Draft = {text: string; valid: boolean; changed: boolean};

// Keep the full editor on its own SSO origin. Only this top-level dashboard
// and its explicit Save action can mutate the instance. Never forward a token.
export function PipecatFlowEditor({name}: {name: string}) {
  const frame = useRef<HTMLIFrameElement>(null);
  const channel = useRef<MessagePort | null>(null);
  const saved = useRef<PipecatFlow | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [draft, setDraft] = useState<Draft>();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [waiting, setWaiting] = useState(false);
  const origin = `https://${name}.pipecat.${location.host}`;

  useEffect(() => {
    if (window !== window.top || !/^[a-z0-9]([-a-z0-9]{0,43}[a-z0-9])?$/.test(name)) {
      setError('Open the editor from a Pipecat instance.');
      return;
    }
    let active = true;
    api.pipecatFlow('pipecat-' + name).then(state => {
      if (!state?.revision || typeof state.flow !== 'string') throw new Error('Sign in to the dashboard and reload.');
      if (active) {
        saved.current = state;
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
    if (!draft?.changed) return;
    const warn = (event: BeforeUnloadEvent) => {event.preventDefault(); event.returnValue = true;};
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [draft?.changed]);

  async function save() {
    if (!saved.current || busy || !draft?.changed || !draft.valid) return;
    setBusy(true);
    setError('');
    setMessage('');
    try {
      const result = await api.savePipecatFlow('pipecat-' + name, draft.text, saved.current.revision);
      if (!result?.revision || !result.flow) throw new Error('Save not confirmed. Export your draft and reload.');
      saved.current = result;
      channel.current?.postMessage({type: 'saved', flow: result.flow});
      setMessage('Saved. Wait for the instance to be Ready before reconnecting.');
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Save not confirmed. Export your draft and reload.');
    } finally {setBusy(false);}
  }

  return <main className="pipecat-editor">
    <header>
      <a href="/#/services">Services</a>
      <strong>Flows Editor · {name}</strong>
      <Button variant="primary" disabled={!draft?.valid || !draft.changed || busy} onClick={save}>
        {busy ? 'Saving…' : 'Save to instance'}
      </Button>
      <small>Saving may interrupt calls. Use prompt nodes and direct transitions only.</small>
    </header>
    {error && <p role="alert">{error}</p>}
    {!error && <p role="status">{!draft ? 'Loading instance flow…' :
      !draft.valid ? 'Fix the flow errors before saving.' : draft.changed ? 'Unsaved changes' : message || 'Instance flow loaded'}</p>}
    {waiting && !draft && <p>Editor not connected. <a href={origin} target="_blank" rel="noopener noreferrer">Open Pipecat</a> to check access, then reload this tab.</p>}
    {loaded && <iframe ref={frame} title="Pipecat flow canvas" src={origin + '/editor/'} referrerPolicy="no-referrer" />}
  </main>;
}
