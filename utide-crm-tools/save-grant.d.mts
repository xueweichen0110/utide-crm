export function grantDirFromEnv(env?: NodeJS.ProcessEnv): string;
export function grantFile(dir: string, actor: string, session: string): string;
export function readGrant(dir: string, actor: string, session: string, key: string, now?: number): string | null;
