// Local evaluation only. Resolve through HTTPS, then CONNECT to a validated IP.
import http from 'node:http';
import https from 'node:https';
import tls from 'node:tls';
import net from 'node:net';
import {execFile} from 'node:child_process';
import {promisify} from 'node:util';
import {fileURLToPath} from 'node:url';
import {publicAddress} from '../modules/iqs_search/public-fetch.mjs';
const execute=promisify(execFile);
const python=fileURLToPath(new URL('../.venv/Scripts/python.exe',import.meta.url));
const helper=fileURLToPath(new URL('./local_proxy_metadata.py',import.meta.url));
export async function localProxyFetch(value,{redirects=3}={}){
 const url=new URL(value);
 if(url.protocol!=='https:'||url.username||url.password||url.port&&url.port!=='443')throw Error('unsupported_public_target');
 const literal=url.hostname.replace(/^\[|\]$/g,'');
 if(literal==='localhost'||literal.endsWith('.localhost')||net.isIP(literal)&&!publicAddress(literal))throw Error('non_public_address');
 const {stdout}=await execute(python,[helper,url.hostname],{timeout:18000,maxBuffer:16000});
 const metadata=JSON.parse(stdout);
 if(!metadata.addresses.length||metadata.addresses.some(ip=>!publicAddress(ip)))throw Error('non_public_address');
 const proxy=new URL(metadata.proxy);
 if(!['127.0.0.1','[::1]','::1'].includes(proxy.hostname)||proxy.protocol!=='http:'||proxy.username||proxy.password)throw Error('unsupported_local_proxy');
 const response=await new Promise((resolve,reject)=>{
  const tunnel=http.request({hostname:proxy.hostname.replace(/^\[|\]$/g,''),port:proxy.port||80,method:'CONNECT',path:metadata.addresses[0]+':443',headers:{host:metadata.addresses[0]+':443'},signal:AbortSignal.timeout(20000)});
  tunnel.on('error',()=>reject(Error('proxy_connect_failed')));
  tunnel.on('connect',(res,socket,head)=>{
   if(res.statusCode!==200){socket.destroy();reject(Error('proxy_connect_failed'));return;}
   if(head.length)socket.unshift(head);
   const agent=new https.Agent({keepAlive:false});
   agent.createConnection=()=>tls.connect({socket,servername:url.hostname,rejectUnauthorized:true});
   const req=https.get(url,{agent,signal:AbortSignal.timeout(20000),headers:{accept:'text/html,text/plain','user-agent':'utide-research/1.0'}},async r=>{
    const chunks=[];let size=0;
    try{
     for await(const chunk of r){size+=chunk.length;if(size>2*1024*1024){r.destroy();throw Error('response_too_large');}chunks.push(chunk);}
     const headers=new Headers();for(const [k,v] of Object.entries(r.headers))if(v!==undefined)headers.set(k,Array.isArray(v)?v.join(','):v);
     const result=new Response([204,205,304].includes(r.statusCode)?null:Buffer.concat(chunks),{status:r.statusCode,headers});
     Object.defineProperty(result,'url',{value:url.href});resolve(result);
    }catch(e){reject(e);}finally{agent.destroy();}
   });req.on('error',()=>{agent.destroy();reject(Error('proxy_https_failed'));});
  });tunnel.end();
 });
 if(response.status>=300&&response.status<400){
  if(!redirects||!response.headers.get('location'))throw Error('redirect_limit');
  return localProxyFetch(new URL(response.headers.get('location'),url),{redirects:redirects-1});
 }
 return response;
}
