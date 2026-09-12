"""Expose ONLY this app through a trusted HTTPS reverse proxy, never app.api."""
import secrets
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from app.agent import mail_setup

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

PAGE = '''<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>个人企微邮箱配置</title><h2>个人企微邮箱配置</h2>
<p>请勿转发此页面链接。10分钟有效，成功保存后失效。</p>
<p id="account">正在验证链接…</p><form id="form">
<label>邮箱授权码 <input id="password" type="password" autocomplete="new-password" required maxlength="512"></label><br>
<label>本人邮件签名（纯文本）<br><textarea id="signature" rows="8" maxlength="4000" required></textarea></label><br>
<button id="save" disabled>验证连接并保存</button></form><p id="result"></p>
<script nonce="NONCE">
const token=location.hash.slice(1); history.replaceState(null,'',location.pathname);
async function call(path,body){const r=await fetch(path,{method:'POST',headers:{'Authorization':'Bearer '+token,'Content-Type':'application/json'},body:JSON.stringify(body)});return r.json();}
call('/info',{}).then(r=>{document.getElementById('account').textContent=r.address||r.error;document.getElementById('save').disabled=!r.address;});
document.getElementById('form').onsubmit=async e=>{e.preventDefault();const b=document.getElementById('save');b.disabled=true;try{const r=await call('/save',{password:document.getElementById('password').value,signature:document.getElementById('signature').value});document.getElementById('result').textContent=r.message||r.error;document.getElementById('password').value='';if(!r.message)b.disabled=false;}catch{document.getElementById('result').textContent='连接失败，请重新申请链接。';}};
</script>'''


@app.middleware('http')
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers['Cache-Control'] = 'no-store'
    response.headers['Referrer-Policy'] = 'no-referrer'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY'
    return response


@app.get('/')
def page():
    nonce = secrets.token_urlsafe(24)
    return HTMLResponse(PAGE.replace('NONCE', nonce), headers={
        'Content-Security-Policy': f"default-src 'none'; script-src 'nonce-{nonce}'; connect-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"})


@app.post('/{operation}')
async def submit(operation: str, request: Request):
    from starlette.concurrency import run_in_threadpool
    try:
        if request.headers.get('origin') != mail_setup.base_url():
            raise ValueError('请求来源无效。')
        auth = request.headers.get('authorization', '')
        if not auth.startswith('Bearer '): raise ValueError('链接无效。')
        token = auth[7:]
        actor = await run_in_threadpool(mail_setup.token_actor, token)
        if operation == 'info':
            from app.agent.mail_accounts import MAIL_ACCOUNTS
            return {'address': MAIL_ACCOUNTS[actor][0]}
        if operation != 'save': raise ValueError('不支持的操作。')
        data = b''
        async for chunk in request.stream():
            data += chunk
            if len(data) > 24000: raise ValueError('请求过大。')
        import json
        payload = json.loads(data)
        await run_in_threadpool(mail_setup.save_account, token, payload.get('password'), payload.get('signature'))
        return {'message': '邮箱验证及签名保存成功。请关闭页面。未发送邮件。'}
    except ValueError as exc:
        return JSONResponse({'error': str(exc)}, status_code=400)
    except Exception:
        return JSONResponse({'error': '配置失败，请重新申请链接或联系管理员。'}, status_code=400)
