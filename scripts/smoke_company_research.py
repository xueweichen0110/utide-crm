"""Admin smoke test through the real signed API; never prints bridge credentials."""
import argparse
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import socket
import time
import urllib.request
from app.access_control import trusted_bridge_peer

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--actor',required=True)
    group=parser.add_mutually_exclusive_group(required=True);group.add_argument('--company',action='append');group.add_argument('--job-id')
    args=parser.parse_args()
    action={'action':'company_status','job_id':args.job_id} if args.job_id else {
        'action':'company_start','companies':[{'company_name':name} for name in args.company]}
    body=json.dumps({'research_action':action}).encode();path='/api/agent/chat'
    key=Path(os.environ['UTIDE_BRIDGE_KEY_PATH']).read_text().strip()
    timestamp=str(int(time.time()));nonce=secrets.token_hex(16)
    canonical='\n'.join([timestamp,nonce,'POST',path,args.actor,'single',hashlib.sha256(body).hexdigest()])
    headers={'content-type':'application/json','x-utide-actor':args.actor,'x-utide-chat':'single',
        'x-utide-timestamp':timestamp,'x-utide-nonce':nonce,'x-utide-signature':hmac.new(key.encode(),canonical.encode(),hashlib.sha256).hexdigest()}
    hosts=['127.0.0.1',*socket.gethostbyname_ex(socket.gethostname())[2]]
    host=next((value for value in hosts if trusted_bridge_peer(value)),None)
    if not host:raise SystemExit('No local container address is allowed by the existing bridge policy; configuration unchanged.')
    request=urllib.request.Request('http://'+host+':8000'+path,data=body,headers=headers,method='POST')
    with urllib.request.urlopen(request,timeout=30) as response:
        result=json.loads(response.read(60000))
    print(json.dumps(result,ensure_ascii=False))

if __name__=='__main__':main()
