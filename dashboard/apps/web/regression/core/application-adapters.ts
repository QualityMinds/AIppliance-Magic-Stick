/** Repository-owned UI adapters, not another application/capability catalog. */
export type ApplicationAdapter='pipecat-availability-v1'|'semantic-chat-v1'|'hermes-terminal-v1';
export function applicationAdapter(type:string):ApplicationAdapter {
  return type==='pipecat'?'pipecat-availability-v1':type==='hermes'?'hermes-terminal-v1':'semantic-chat-v1';
}
export function repositoryAppAdapter(value:{type?:unknown;adapter?:unknown}) {
  return value.type==='pipecat'?value.adapter==='pipecat-availability-v1':value.adapter==='semantic-chat-v1'||value.type==='hermes'&&value.adapter==='hermes-terminal-v1';
}
