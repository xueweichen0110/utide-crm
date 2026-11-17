"""Private stdout protocol for the local evaluation adapter; never log proxy values."""
import json,sys,requests,ipaddress
from urllib.parse import urlparse
host=sys.argv[1]
proxy=requests.utils.get_environ_proxies('https://'+host).get('https','')
u=urlparse(proxy)
if u.scheme!='http' or u.username or u.password or not ipaddress.ip_address(u.hostname).is_loopback:
    raise SystemExit('supported_local_proxy_required')
response=requests.get('https://cloudflare-dns.com/dns-query',params={'name':host,'type':'A'},headers={'accept':'application/dns-json'},timeout=12)
response.raise_for_status()
addresses=[x['data'] for x in response.json().get('Answer',[]) if x.get('type')==1]
print(json.dumps({'proxy':proxy,'addresses':addresses}))
