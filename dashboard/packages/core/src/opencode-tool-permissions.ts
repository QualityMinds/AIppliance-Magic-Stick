import type {OpenCodePermissionMode, OpenCodeToolPermissions} from '@magicstick/dashboard-contracts';

export const openCodeToolFields = [
  {id: 'inspect', label: 'Read and search project files'},
  {id: 'edit', label: 'Create and edit project files'},
] as const satisfies readonly {id: keyof OpenCodeToolPermissions; label: string}[];

export const openCodeToolModeLabels: Record<OpenCodePermissionMode, string> = {
  allow: 'Allow', ask: 'Ask every time', deny: 'Deny',
};

export const openCodeToolPermissionsChanged = (saved: OpenCodeToolPermissions, draft: OpenCodeToolPermissions) =>
  openCodeToolFields.some(({id}) => saved[id] !== draft[id]);
