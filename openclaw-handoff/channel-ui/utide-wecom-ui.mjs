// Presentation only. Original model text stays untouched for native card parsing.
const uiFrames = new WeakSet();
export const isUiTurn = (route, chatType) => ['wecom-crm','wecom-crm-production'].includes(route?.agentId) && chatType === 'direct';
export function enableUiFrame(frame) { uiFrames.add(frame); }

function jsonEnd(text, start) {
  let depth = 0, quote = '', escaped = false;
  for (let i = start; i < text.length; i++) {
    const c = text[i];
    if (quote) {
      if (escaped) escaped = false;
      else if (c === '\\') escaped = true;
      else if (c === quote) quote = '';
    } else if (c === '"' || c === "'") quote = c;
    else if (c === '{' || c === '[') depth++;
    else if ((c === '}' || c === ']') && --depth === 0) return i + 1;
  }
  return text.length;
}

export function sanitizeUiText(value, { preview = false } = {}) {
  const text = String(value ?? '');
  const lines = text.split('\n'), output = [];
  for (let i = 0; i < lines.length; i++) {
    const open = lines[i].match(/^\s*(`{3,}|~{3,})([\w-]*)\s*(.*)$/);
    if (!open) {
      if (!(preview && i === lines.length - 1 && /^\s*`{1,2}\s*$/.test(lines[i]))) output.push(lines[i]);
      continue;
    }
    const closing = new RegExp(`^\\s*${open[1][0]}{${open[1].length},}\\s*$`);
    let end = i + 1;
    while (end < lines.length && !closing.test(lines[end])) end++;
    const content = [open[3], ...lines.slice(i + 1, end)].join('\n').trim();
    const language = open[2].toLowerCase();
    const hidden = /^(json|jsonc|template[_-]?card|wecom[_-]?card)$/.test(language)
      || (!language && /^[{[]/.test(content))
      || /["'](?:card_type|template_card|confirmation_token|mail_action|lead_action|mail_batch_action)["']\s*:/.test(content);
    if (!hidden) output.push(...lines.slice(i, Math.min(end + 1, lines.length)));
    i = end;
  }
  const fenced = output.join('\n');
  const startRe = /(?:^|\n)[ \t]*([{[])/g;
  let result = '', cursor = 0, match;
  while ((match = startRe.exec(fenced))) {
    const start = match.index + match[0].length - 1;
    if (!/["'](?:card_type|template_card|mail_action|lead_action|mail_batch_action|confirmation_token)["']\s*:/.test(fenced.slice(start, start + 256))) continue;
    result += fenced.slice(cursor, start);
    cursor = jsonEnd(fenced, start);
    startRe.lastIndex = cursor;
  }
  // Presentation only: repair a missing boundary before a bold numbered heading.
  // Leave decimals, normal sentences, existing newlines and fenced code intact.
  const visible = result + fenced.slice(cursor);
  let code = false;
  const separated = visible.split('\n').map(line => {
    if (/^\s*(`{3,}|~{3,})/.test(line)) { code = !code; return line; }
    return code ? line : line.replace(/(\S)[ \t]*(?=\*\*\d{1,3}[.、][ \t]+\S)/g, '$1\n\n')
      .replace(/([^\s#])[ \t]*(?=#{1,6}[ \t]+[^#\s])/g,'$1\n\n')
      .replace(/^(.+?)\|\s*(项目|地点|设施|部门)\s*\|/u,'$1\n| $2 |')
      .replace(/\|\|\s*(项目|地点|设施|部门)\s*\|/gu,'|\n| $1 |');
  }).join('\n');
  return tablesToLists(separated);
}

function tablesToLists(text) {
  const lines=text.split('\n'),out=[];
  let code=false;
  const cells=line=>/^\s*\|.*\|\s*$/.test(line)
    ? line.trim().slice(1,-1).split(/(?<!\\)\|/).map(value=>value.trim().replace(/\\\|/g,'|')) : null;
  for(let i=0;i<lines.length;i++){
    if(/^\s*(`{3,}|~{3,})/.test(lines[i])){code=!code;out.push(lines[i]);continue;}
    if(code){out.push(lines[i]);continue;}
    const header=cells(lines[i]),next=cells(lines[i+1]||'');
    const delimiter=next?.every(value=>/^:?-{3,}:?$/.test(value));
    if(!header || header.length<2 || !next || next.length!==header.length
      || (!delimiter && !/^(?:项目|字段|地点|设施|部门|公司|姓名)$/.test(header[0]))){out.push(lines[i]);continue;}
    let cursor=i+(delimiter?2:1),records=[];
    while(cursor<lines.length){
      const row=cells(lines[cursor]);if(!row||row.length!==header.length)break;
      if(row.every(value=>/^:?-{3,}:?$/.test(value)))break;
      if(/^(?:项目|字段)$/.test(header[0]))records.push(`• ${row[0]}：${row[1]}${row.slice(2).map((value,index)=>value?`（${header[index+2]}：${value}）`:'').join('')}`);
      else records.push(row.map((value,index)=>value?`${index===0?'• ':''}${header[index]}：${value}`:'').filter(Boolean).join('\n'));
      cursor++;
    }
    if(!records.length){out.push(lines[i]);continue;}
    out.push(records.join('\n\n'));i=cursor-1;
  }
  return out.join('\n');
}

export function uiText(frame, text, finish = false) {
  if (!uiFrames.has(frame)) return text;
  return sanitizeUiText(text, { preview: !finish }).trim()
    || (finish ? '本次结果暂未能完整展示，请重新生成。' : '正在整理结果。');
}

function toolStage(name, args) {
  const tool = String(name ?? '').split(/[./]/).at(-1);
  if (tool === 'read') return '正在读取本次任务所需资料。';
  if (tool === 'web_search') return '正在查询公开资料。';
  if (tool === 'web_fetch') return '正在核实网页内容。';
  if (['search_query','search','web_search_exa'].includes(tool)) return '正在查询公开资料。';
  if (['open','fetch','crawl','scrape'].includes(tool)) return '正在读取网页资料。';
  if (['exec','exec_command','run','bash'].includes(tool)) return '正在执行查询或资料处理步骤，等待返回。';
  if (['utide_search_customers', 'utide_search_contacts', 'utide_search_ai_customers'].includes(tool)) return '正在查询你可访问的客户资料。';
  if (tool === 'utide_agent_command') {
    const batch=args?.mail_batch_action?.action;
    if (batch==='status') return '正在查询邮件名单批次的实际进度与逐条结果。';
    if (batch==='generate') return '正在提交邮件建议生成任务；随后查询批次实际进度。';
    if (batch==='review') return '正在准备所选邮件的审核预览，等待你确认。';
    if (batch==='resume') return '正在恢复邮件名单任务，核对已处理与待处理记录。';
    if (batch==='edit') return '正在更新你指定的邮件建议。';
    if (batch==='exclude') return '正在排除你指定的名单记录。';
    const lead=args?.lead_action?.action;
    if (lead==='ensure') return '正在查重，核对并登记本人线索。';
    if (lead==='search') return '正在查询本人销售线索。';
    if (lead==='convert') return '正在准备转客户预览，等待你审核。';
    if (args?.mail_action?.action==='draft') return '正在准备邮箱草稿预览，等待你审核。';
    if (typeof args?.confirmation_token==='string') {
      if (args.confirmation_token.startsWith('lc.')) return '正在执行你已确认的线索转客户操作。';
      if (args.confirmation_token.startsWith('mp.')) return '正在保存你已审核的邮箱草稿。';
    }
    return '正在处理你的业务操作。';
  }
  return '正在执行本次任务所需操作。';
}

export function createProgress({ enabled = false, send, readText = () => '', warn = () => {}, intervalMs = 15000, minGapMs = 1000, sendTimeoutMs = 4000 }) {
  let active = false, phase = '已开始：准备处理你的请求。', timer, inFlight = null, lastSent = 0, partialText = '';
  async function publish(heartbeat = false) {
    if (!active || inFlight || Date.now() - lastSent < minGapMs) return false;
    const prefix = sanitizeUiText(partialText || readText(), { preview: true }).trim();
    const line = heartbeat ? `仍在处理：${phase.replace(/^已开始：/, '')}` : phase;
    const text = prefix ? `${prefix}\n\n${line}` : line;
    let deadline;
    const task = Promise.resolve().then(() => {
      if (!active) return 'skipped';
      return Promise.race([
        send(text),
        new Promise((_, reject) => { deadline = setTimeout(() => reject(new Error('progress timeout')), sendTimeoutMs); }),
      ]);
    }).then(result => {
      if (result === 'skipped') return false;
      lastSent = Date.now();
      return true;
    }).catch(() => { warn('阶段提示暂未送达，继续处理请求。'); return false; }).finally(() => clearTimeout(deadline));
    inFlight = task;
    try { return await task; }
    finally { if (inFlight === task) inFlight = null; }
  }
  return {
    async start() {
      if (!enabled || active) return false;
      active = true;
      if (intervalMs > 0) {
        timer = setInterval(() => { void publish(true); }, intervalMs);
        timer.unref?.();
      }
      return publish();
    },
    toolStart(event) { phase = toolStage(event?.name,event?.args); return publish(); },
    partial(payload) {
      if (!active || !payload || (payload.phase && !['commentary','final','answer'].includes(payload.phase))) return false;
      if (typeof payload.text !== 'string' || !payload.text.trim()) return false;
      partialText = payload.text;
      phase = '正在处理，结果将继续更新。';
      return publish();
    },
    toolResult() { phase = '正在整理已返回的信息。'; return publish(); },
    async stop() {
      active = false;
      clearInterval(timer);
      if (inFlight) await inFlight;
    },
  };
}
