export type BridgeConfig = {
  apiOrigin?: string;
  bridgeKeyPath?: string;
  accountRoutes?: Record<string,{agentId:string;apiOrigin:string;bridgeKeyPath:string}>;
};
export function resolveBridge(config:BridgeConfig,context:{
  agentId?:string;accountId?:string;channel?:string;actor?:string;sessionKey?:string;
}):{actor:string;origin:string;keyPath:string};
