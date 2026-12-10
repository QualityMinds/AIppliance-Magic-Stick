import {useState} from 'react';
import {useMutation, useQuery} from '@tanstack/react-query';
import {OPEN_CODE_PERMISSION_MODES, type OpenCodePermissionMode, type OpenCodeToolPermissionState,
  type OpenCodeToolPermissionUpdate, type SharingPrincipal} from '@magicstick/dashboard-contracts';
import {openCodeToolFields, openCodeToolModeLabels, openCodeToolPermissionsChanged} from '@magicstick/dashboard-core';
import {api} from '../api';
import {Button, Dialog, ErrorNotice, Field, Loading} from '../components';

const Editor = ({initial, reload, onClose}: {initial: OpenCodeToolPermissionState; reload: () => void; onClose: () => void}) => {
  const [saved, setSaved] = useState(initial);
  const [rules, setRules] = useState(initial.permissions);
  const [managers, setManagers] = useState(initial.managers);
  const [notice, setNotice] = useState('');
  const [search, setSearch] = useState('');
  const [query, setQuery] = useState('');
  const [nominees, setNominees] = useState<SharingPrincipal[]>([]);
  const directory = useQuery({queryKey: ['instance-principals', 'users', query, 0],
    queryFn: () => api.instancePrincipals('users', query, 0), enabled: Boolean(saved.canSearchManagers && query)});
  const candidates = [...saved.eligibleManagers, ...nominees.filter((user) => !saved.eligibleManagers.some((known) => known.id === user.id))];
  const mutation = useMutation({
    mutationFn: (update: OpenCodeToolPermissionUpdate) => api.updateOpenCodeToolPermissions(initial.name, update),
    onSuccess: (result, update) => {
      setSaved(result);
      if ('permissions' in update) setRules(result.permissions);
      else setManagers(result.managers);
      setNotice('permissions' in update
        ? 'Tool permissions saved. The running OpenCode instance applies them when it restarts.'
        : 'Workspace managers saved.');
    },
  });
  const token = {uid: saved.uid, expectedRevision: saved.revision};
  const rulesChanged = !saved.managed || openCodeToolPermissionsChanged(saved.permissions, rules);
  const managersChanged = managers.length !== saved.managers.length || managers.some((id) => !saved.managers.includes(id));
  const pending = mutation.isPending;
  return <div className="stack">
    <p className="muted">These rules control the OpenCode agent in this workspace. They do not change who can sign in or what a person can do in the separate workspace terminal. Native shell and integrations stay restricted.</p>
    {!saved.managed && <div className="notice">OpenCode still uses its native project tool defaults. Saving here enables managed rules.</div>}
    {!saved.canEdit && <div className="notice">Only a workspace manager can change these rules. An administrator can delegate management to an already shared user.</div>}
    <fieldset className="sharing-fields" disabled={!saved.canEdit || pending}><legend>Agent tool rules</legend>
      <div className="form-grid">
        {openCodeToolFields.map(({id, label}) => <Field label={label} key={id}><select value={rules[id]}
          onChange={(event) => setRules((current) => ({...current, [id]: event.target.value as OpenCodePermissionMode}))}>
          {OPEN_CODE_PERMISSION_MODES.map((mode) => <option value={mode} key={mode}>{openCodeToolModeLabels[mode]}</option>)}
        </select></Field>)}
      </div>
      <p className="muted">“Ask every time” uses OpenCode’s one-time approval. “Deny” revokes access, including previously remembered approvals.</p>
      <div className="actions"><Button type="button" variant="primary" disabled={!rulesChanged || pending || !saved.canEdit} onClick={() => {
        setNotice(''); mutation.mutate({...token, permissions: rules});
      }}>Save tool rules</Button></div>
    </fieldset>
    {saved.canDelegate && <fieldset className="sharing-fields" disabled={pending}><legend>Workspace managers</legend>
      <p className="muted">Only users already shared on this workspace can become managers. Managers may change rules and delegate management.</p>
      {saved.canSearchManagers && <div className="stack compact">
        <p className="muted">Search for a user with access through a group or the required role. Access alone does not grant management.</p>
        <Field label="Find a workspace user"><input value={search} maxLength={128} onChange={(event) => setSearch(event.target.value)} /></Field>
        <div className="actions"><Button type="button" disabled={!search.trim()} onClick={() => setQuery(search.trim())}>Search users</Button></div>
        <ErrorNotice error={directory.error} />
        {directory.isFetching && <p className="muted">Searching users…</p>}
        {query && directory.data?.items.length === 0 && <p className="muted">No matching users.</p>}
        <div className="sharing-results">{(directory.data?.items ?? []).filter((item) => !candidates.some((known) => known.id === item.id)).map((item) =>
          <Button key={item.id} type="button" variant="ghost" disabled={managers.length >= 100} onClick={() => {
            setNominees((previous) => [...previous, item]); setManagers((previous) => [...previous, item.id]);
          }}>+ {item.name}</Button>)}</div>
      </div>}
      {candidates.length ? <div className="stack compact">
        {candidates.map((item) => <label className="check-field" key={item.id}>
          <input type="checkbox" checked={managers.includes(item.id)} onChange={(event) => {
            const checked = event.target.checked;
            setManagers((current) => checked ? [...current, item.id] : current.filter((id) => id !== item.id));
          }} />{item.name}
        </label>)}
      </div> : <p className="muted">Share the workspace with a user before assigning a manager.</p>}
      <div className="actions"><Button type="button" disabled={!managersChanged} onClick={() => {
        setNotice(''); mutation.mutate({...token, managers});
      }}>Save managers</Button></div>
    </fieldset>}
    <ErrorNotice error={mutation.error} />
    {notice && <p role="status">{notice}</p>}
    <div className="form-actions"><Button type="button" variant="ghost" disabled={pending} onClick={reload}>Reload</Button><Button type="button" onClick={onClose}>Close</Button></div>
  </div>;
};

export const OpenCodeToolPermissionsDialog = ({name, onClose}: {name: string; onClose: () => void}) => {
  const [read, setRead] = useState(0);
  const query = useQuery({queryKey: ['opencode-tool-permissions', name, read], queryFn: () => api.openCodeToolPermissions(name),
    refetchOnWindowFocus: false, refetchOnReconnect: false, refetchOnMount: 'always'});
  return <Dialog open title="Tool permissions" description={name} onClose={onClose}>
    {query.isFetching ? <Loading /> : query.error ? <><ErrorNotice error={query.error} />
      <Button type="button" onClick={() => setRead((count) => count + 1)}>Reload</Button></> :
      query.data && <Editor key={read} initial={query.data} reload={() => setRead((count) => count + 1)} onClose={onClose} />}
  </Dialog>;
};
