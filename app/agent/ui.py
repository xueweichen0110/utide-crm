AGENT_HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Utide 销售情报智能体</title>
  <style>
    :root { color-scheme: light; font-family: Inter, "PingFang SC", sans-serif; }
    body { margin: 0; background: #f4f7fb; color: #172033; }
    main { max-width: 920px; margin: 36px auto; padding: 0 20px; }
    header { margin-bottom: 22px; }
    h1 { margin: 0 0 8px; font-size: 30px; }
    .sub { color: #667085; }
    #chat { min-height: 460px; background: white; border: 1px solid #e4e7ec; border-radius: 18px; padding: 20px; box-shadow: 0 10px 30px #243b5310; }
    .msg { max-width: 82%; margin: 12px 0; padding: 13px 15px; border-radius: 14px; white-space: pre-wrap; line-height: 1.55; }
    .user { margin-left: auto; background: #175cd3; color: white; }
    .agent { background: #f2f4f7; }
    .error { background: #fef3f2; color: #b42318; }
    .chips { display: flex; flex-wrap: wrap; gap: 8px; margin: 14px 0; }
    .chips button, .confirm { border: 0; border-radius: 999px; padding: 9px 13px; cursor: pointer; }
    .chips button { background: #eaf2ff; color: #174ea6; }
    .confirm { margin-top: 10px; background: #067647; color: white; }
    form { display: flex; gap: 10px; margin-top: 14px; }
    input { flex: 1; padding: 14px; border: 1px solid #d0d5dd; border-radius: 12px; font-size: 16px; }
    form button { border: 0; border-radius: 12px; padding: 0 22px; background: #175cd3; color: white; font-size: 16px; cursor: pointer; }
    pre { overflow: auto; padding: 12px; background: #101828; color: #d1e9ff; border-radius: 10px; font-size: 12px; }
    table { width: 100%; border-collapse: collapse; margin-top: 10px; font-size: 13px; }
    th, td { text-align: left; padding: 8px; border-bottom: 1px solid #e4e7ec; }
  </style>
</head>
<body><main>
  <header><h1>Utide 销售情报智能体</h1><div class="sub">Mac 本地 MVP · 草稿需确认 · 不自动发送邮件</div></header>
  <section id="chat"></section>
  <div class="chips" id="chips"></div>
  <form id="form"><input id="message" autocomplete="off" placeholder="例如：查看仪表盘和回复率"><button>发送</button></form>
</main><script>
const chat = document.querySelector('#chat'), chips = document.querySelector('#chips');
const examples = ['查看外联概览','今日待跟进','查看退信客户','查看待复核回复','查看重复发送风险','监控企微邮箱回复'];
function bubble(text, cls='agent') { const d=document.createElement('div'); d.className='msg '+cls; d.textContent=text; chat.appendChild(d); chat.scrollTop=chat.scrollHeight; return d; }
function showTable(rows) { if(!rows?.length) return; const keys=Object.keys(rows[0]); const t=document.createElement('table'); const head=t.createTHead().insertRow(); keys.forEach(k=>{const cell=document.createElement('th');cell.textContent=k;head.appendChild(cell)}); const body=t.createTBody(); rows.forEach(r=>{const line=body.insertRow();keys.forEach(k=>{line.insertCell().textContent=r[k]??''})});chat.appendChild(t); }
async function ask(message, token=null) {
  if(message) bubble(message,'user');
  const hold=bubble('正在处理…');
  try { const res=await fetch('/api/agent/chat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({message:message||'',confirmation_token:token})}); const data=await res.json(); hold.remove(); const b=bubble(data.message,data.type==='error'?'error':'agent');
    if(Array.isArray(data.data)) showTable(data.data);
    if(data.output){const p=document.createElement('pre');p.textContent=data.output;chat.appendChild(p);}
    if(data.confirmation_token){const btn=document.createElement('button');btn.className='confirm';btn.textContent='确认执行';btn.onclick=()=>{btn.disabled=true;ask('',data.confirmation_token)};b.appendChild(document.createElement('br'));b.appendChild(btn);}
  } catch(e){hold.textContent='连接失败：'+e;hold.className='msg error';}
}
examples.forEach(x=>{const b=document.createElement('button');b.textContent=x;b.onclick=()=>ask(x);chips.appendChild(b)});
document.querySelector('#form').onsubmit=e=>{e.preventDefault();const i=document.querySelector('#message');if(i.value.trim())ask(i.value.trim());i.value='';};
bubble('你好，我可以查询优先客户、运行 AI 筛选、创建企微邮箱草稿并监控回复。涉及写入的操作会先请你确认。');
</script></body></html>"""
