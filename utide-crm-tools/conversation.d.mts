export class ConversationStore {
  constructor(dir?:string,now?:()=>number);
  bind(data:Record<string,unknown>):any;
  read(who:Record<string,unknown>):any;
  ask(who:Record<string,unknown>,data:Record<string,unknown>):any;
  previewRequestKey(who:Record<string,unknown>,items:unknown[]):string;
}
