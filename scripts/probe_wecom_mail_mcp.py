"""Read-only MCP discovery; never calls a mail tool or prints the private URL."""
import argparse
import json
from pathlib import Path
import urllib.request
from urllib.parse import urlsplit


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',required=True)
    args=parser.parse_args()
    try:
        config=json.loads(Path(args.config).read_text(encoding='utf-8'))
        server=config['mcpServers']['企业微信邮箱']
        url=server['url'];parsed=urlsplit(url)
        if parsed.scheme!='https' or parsed.hostname!='qyapi.weixin.qq.com' or parsed.username or parsed.password:
            raise ValueError('unexpected endpoint')
        headers={'Content-Type':'application/json','Accept':'application/json, text/event-stream'}
        def request(body):
            req=urllib.request.Request(url,data=json.dumps(body).encode(),headers=headers,method='POST')
            with urllib.request.urlopen(req,timeout=30) as response:
                if response.headers.get('Mcp-Session-Id'):headers['Mcp-Session-Id']=response.headers['Mcp-Session-Id']
                raw=response.read(2_000_001)
                if len(raw)>2_000_000:raise ValueError('response too large')
                text=raw.decode('utf-8')
                if not text.strip():return {}
                if 'text/event-stream' in response.headers.get('Content-Type',''):
                    for event in text.replace('\r\n','\n').split('\n\n'):
                        data='\n'.join(line[5:].lstrip() for line in event.splitlines() if line.startswith('data:'))
                        if not data:continue
                        value=json.loads(data)
                        if value.get('id')==body.get('id'):return value
                    raise ValueError('missing RPC response')
                return json.loads(text)
        init=request({'jsonrpc':'2.0','id':1,'method':'initialize','params':{
            'protocolVersion':'2025-03-26','capabilities':{},'clientInfo':{'name':'utide-readonly-probe','version':'1'}}})
        if 'error' in init:raise ValueError('initialization rejected')
        headers['MCP-Protocol-Version']=init['result']['protocolVersion']
        request({'jsonrpc':'2.0','method':'notifications/initialized'})
        result=request({'jsonrpc':'2.0','id':2,'method':'tools/list','params':{}})
        if 'error' in result:raise ValueError('discovery rejected')
        tools=result['result'].get('tools',[])
        print(json.dumps({'read_only':True,'tools':[t['name'] for t in tools],
            'mail_send_schema':next((t.get('inputSchema') for t in tools if t['name']=='mail_send'),None),
            'has_more':bool(result['result'].get('nextCursor'))},ensure_ascii=False,indent=2))
    except Exception as exc:
        # urllib exceptions may contain the credential-bearing URL. Never print them.
        print(json.dumps({'success':False,'stage':'MCP discovery','error_type':type(exc).__name__,
            'http_status':getattr(exc,'code',None),'message':'连接或协议检查失败；未调用邮件工具，未显示凭据。'},ensure_ascii=False))
        raise SystemExit(1)


if __name__=='__main__':main()
