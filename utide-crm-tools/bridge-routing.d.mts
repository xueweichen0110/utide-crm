export type BridgeConfig = {
  apiOrigin?: string;
  bridgeKeyPath?: string;
  accountRoutes?: Record<string,{agentId:string;apiOrigin:string;bridgeKeyPath:string}>;
};
export type BridgeContext = {
  agentId?:string;accountId?:string;channel?:string;actor?:string;sessionKey?:string;
};
export function resolveActor(context:BridgeContext,agentId:string,accountId?:string):
  {actor:string;source:'sender'|'session'};
export function resolveBridge(config:BridgeConfig,context:BridgeContext):
  {actor:string;origin:string;keyPath:string};
