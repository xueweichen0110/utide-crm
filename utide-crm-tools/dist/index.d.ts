import { type ToolPluginFactoryContext } from 'openclaw/plugin-sdk/tool-plugin';
export declare function rejectIdentity(value: unknown): void;
export declare function sender(ctx: ToolPluginFactoryContext<Record<string, never>>['toolContext']): string;
export declare function signedHeaders(actor: string, method: string, path: string, body: string, key: string, timestamp?: string, nonce?: string): {
    'content-type': string;
    'x-utide-actor': string;
    'x-utide-chat': string;
    'x-utide-timestamp': string;
    'x-utide-nonce': string;
    'x-utide-signature': string;
};
declare const _default: import("openclaw/plugin-sdk/tool-plugin").DefinedToolPluginEntry;
export default _default;
