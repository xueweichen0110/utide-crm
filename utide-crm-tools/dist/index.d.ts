import { type ToolPluginFactoryContext } from 'openclaw/plugin-sdk/tool-plugin';
export declare function prettyPreview(preview: Record<string, unknown> | null | undefined): string;
export declare function validConfirmation(value: unknown): boolean;
export declare function rejectIdentity(value: unknown): void;
export declare function sender(ctx: ToolPluginFactoryContext<Record<string, never>>['toolContext']): string;
export declare function signedHeaders(actor: string, method: string, path: string, body: string, key: string, timestamp?: string, nonce?: string): Record<string, string>;
declare const entry: import("openclaw/plugin-sdk/tool-plugin").DefinedToolPluginEntry;
export default entry;
