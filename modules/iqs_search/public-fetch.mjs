// Fetch public evidence only. Pin the validated DNS result to the actual connection.
import dns from 'node:dns';
import net from 'node:net';
import http from 'node:http';
import https from 'node:https';
import {Readable} from 'node:stream';

export function publicAddress(address) {
  if(net.isIP(address)===4) {
    const [a,b]=address.split('.').map(Number);
    return !(a===0 || a===10 || a===127 || a>=224 || a===169&&b===254
      || a===172&&b>=16&&b<=31 || a===192&&[0,168].includes(b)
      || a===100&&b>=64&&b<=127 || a===198&&[18,19].includes(b));
  }
  // Public IPv6 global unicast only; excludes loopback, mapped IPv4, ULA and link-local.
  return net.isIP(address)===6 && /^[23][0-9a-f]{3}:/i.test(address)
    && !/^2001:(?:0:|db8:)/i.test(address) && !/^2002:/i.test(address);
}

export function publicFetch(value,{lookup=dns.lookup,redirects=3,deadline=Date.now()+20000}={}) {
  return new Promise((resolve,reject)=>{
    let url;try{url=new URL(value);}catch{return reject(Error('invalid_url'));}
    if(!['http:','https:'].includes(url.protocol) || url.username || url.password
      || url.port && !['80','443'].includes(url.port))return reject(Error('invalid_url'));
    if(deadline<=Date.now())return reject(Error('fetch_timeout'));
    const hostname=url.hostname.replace(/^\[|\]$/g,'');
    if(net.isIP(hostname) && !publicAddress(hostname))return reject(Error('non_public_address'));
    const request=(url.protocol==='https:'?https:http).get(url,{
      signal:AbortSignal.timeout(Math.max(1,deadline-Date.now())),agent:false,
      headers:{accept:'text/html,text/plain','user-agent':'utide-research/1.0'},
      lookup:(host,options,callback)=>lookup(host,{all:true},(err,addresses)=>{
        if(err)return callback(err);
        if(!addresses.length || addresses.some(x=>!publicAddress(x.address)))return callback(Error('non_public_address'));
        return options.all?callback(null,addresses):callback(null,addresses[0].address,addresses[0].family);
      }),
    },response=>{
      if(response.statusCode>=300 && response.statusCode<400){
        response.resume();
        if(!response.headers.location || redirects<=0)return reject(Error('redirect_limit'));
        let next;try{next=new URL(response.headers.location,url);}catch{return reject(Error('invalid_redirect'));}
        if(url.protocol==='https:' && next.protocol!=='https:')return reject(Error('insecure_redirect'));
        publicFetch(next,{lookup,redirects:redirects-1,deadline}).then(resolve,reject);return;
      }
      const headers=new Headers();
      for(const [key,value] of Object.entries(response.headers))if(value!==undefined)headers.set(key,Array.isArray(value)?value.join(','):value);
      try {
        const result=new Response([204,205].includes(response.statusCode)?null:Readable.toWeb(response),{status:response.statusCode,headers});
        Object.defineProperty(result,'url',{value:url.href});resolve(result);
      } catch(e){response.resume();reject(e);}
    });
    request.on('error',reject);
  });
}
