export function blockTurn(dir:string,actor:string,session:string,key:string,token:string|null):void;
export function turnBlocked(dir:string,actor:string,session:string,key:string,token:string|null):boolean;
export function researchToolDecision(tool:string,task:unknown):{block:boolean;blockReason:string}|undefined;
export function rememberBatch(dir:string,actor:string,session:string,key:string,batchId:string):void;
export function rememberMergeConflict(dir:string,actor:string,session:string,key:string,token:string|null,revision:unknown):void;

export function rememberBatchSendReview(dir:string,actor:string,session:string,key:string,token:unknown):void;
