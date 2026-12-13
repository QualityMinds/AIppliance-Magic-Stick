import React, {useState} from 'react';
import {createRoot} from 'react-dom/client';
import {PipecatClient} from '@pipecat-ai/client-js';
import {PipecatClientProvider, usePipecatClientTransportState} from '@pipecat-ai/client-react';
import {WebSocketTransport, ProtobufFrameSerializer} from '@pipecat-ai/websocket-transport';
import {ConnectButton, UserAudioControl, BotAudioOutput, TooltipProvider} from '@pipecat-ai/voice-ui-kit';
import '@pipecat-ai/voice-ui-kit/styles';
import './style.css';

function Controls({client}) {
  const state = usePipecatClientTransportState();
  const [error, setError] = useState('');
  async function connect() {
    setError('');
    try {
      await client.connect({wsUrl: 'wss://' + location.host + '/voice'});
    } catch {
      setError('Cannot connect. Check microphone permissions and try again.');
    }
  }
  return <>
    <p role="status">{error || state}</p>
    <div className="controls">
      <ConnectButton onConnect={connect} onDisconnect={() => client.disconnect()} />
      <UserAudioControl />
      <BotAudioOutput />
    </div>
  </>;
}

function Assistant() {
  const [lines, setLines] = useState([]);
  const [partial, setPartial] = useState('');
  const [client] = useState(() => new PipecatClient({
    transport: new WebSocketTransport({serializer: new ProtobufFrameSerializer(),
      recorderSampleRate: 16000, playerSampleRate: 24000}),
    enableMic: true, enableCam: false,
    callbacks: {
      onUserTranscript: ({text, final}) => {
        setPartial(final ? '' : text);
        if (final) setLines(old => [...old, {speaker: 'You', text}]);
      },
      onBotTranscript: ({text}) => setLines(old => [...old, {speaker: 'Assistant', text}]),
    },
  }));
  return <PipecatClientProvider client={client}><TooltipProvider>
    <header><h1>Pipecat</h1><a href="/editor/" target="_blank" rel="noopener">Flows Editor ↗</a></header>
    <Controls client={client} />
    <section aria-label="Live transcript"><h2>Live transcript</h2>
      <div role="log">{lines.map(({speaker, text}, index) =>
        <p key={index}><strong>{speaker}</strong> {text}</p>)}{partial && <p>{partial}</p>}</div>
    </section>
  </TooltipProvider></PipecatClientProvider>;
}

createRoot(document.getElementById('root')).render(<Assistant />);
