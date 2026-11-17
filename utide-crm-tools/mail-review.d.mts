export function rememberReview(dir:string,actor:string,session:string,key:string,token:unknown,kind:string):void;
export function bindSendingReview(dir:string,actor:string,session:string,key:string,token:unknown,now?:number):boolean;
export function takeReview(dir:string,actor:string,session:string,key:string,kind:string,now?:number):any;
export function matchesReviewedSubject(text:string,subjectHash:string):boolean;
