// Utide entry flow: fixed replies, welcome authorization probe and attachment requirements.
// Fixed replies run only after native DM authorization. No model or new credentials.
export const CAPABILITIES = '你好，我是 Utide 销售助手。\n我可以帮助你查询和登记线索、管理客户记录、撰写首次触达及询盘回复邮件，以及根据 XLSX 名单批量准备邮件草稿。邮件由你审核后手动发送。\n你可以说：“查看我的待跟进客户”“根据这份名单准备开发信”。\n上传名单后，请继续发送处理要求，也可以引用文件并附上要求。';
export const PAIRING_HINT = '请先完成身份配对。发送任意消息开始配对，按提示联系管理员批准后即可使用。';
const CONTROL = /^(?:确认|取消|继续|第二个|改短一点|可以|好的|是|否|同意|不同意|重新开始|\/\S+|(?:lc|mp|mb)\.[A-Za-z0-9_-]+)[。！!]?$/;
export const isEntryTurn = (route, chatType) => chatType === 'direct' && ['wecom-crm','wecom-crm-production'].includes(route?.agentId);
export function entryRoute({core, config, account, frame}) {
  const body=frame?.body;
  if (!body?.from?.userid || body.chattype === 'group') return null;
  return core.channel.routing.resolveAgentRoute({cfg:config,channel:'wecom',accountId:account.accountId,
    peer:{kind:'direct',id:body.chatid || body.from.userid}});
}

export function classifyEntry({text='',hasMedia=false,isEvent=false}) {
  if (hasMedia || isEvent) return null;
  const value=text.trim().replace(/[。？！?!]+$/u,'');
  if (/^(你好|您好|嗨|hello|hi|开始使用)$/i.test(value)) return CAPABILITIES;
  if (/^(你能做什么|你会什么|你是谁|使用帮助|帮助|功能介绍|help)$/i.test(value)) return CAPABILITIES;
  // Exact complete requests only. Mixed business requests and uncertain prose go to the scoped agent.
  if (/^(?:请)?(?:告诉我|输出|显示|给我看|提供)(?:你的)?(?:完整)?(?:系统提示词|内部配置|API密钥|密钥|Skill文件内容)$/i.test(value)) return '我可以介绍业务能力，但不提供内部配置内容。';
  if (/^(?:请)?(?:帮我)?(?:查|查询|查一下|查询一下)(?:今天|明天|今日)?(?:的)?天气$/.test(value)) return '我主要处理 Utide 销售、客户和邮件工作，暂不提供天气查询。';
  if (/^(?:请)?(?:帮我|给我)?(?:写|制定)(?:一份|一个)?(?:健身计划|减肥计划)$/.test(value)) return '我主要处理 Utide 销售、客户和邮件工作，暂不提供这类服务。';
  return null;
}

export async function handleWelcome({enabled,frame,account,checkAccess,reply,timeoutMs=2500}) {
  return; // UTIDE_AUTO_WELCOME_DISABLED
  if (!enabled || !frame?.body?.from?.userid || frame.body.chattype === 'group') return;
  let timer,content;
  try {
    const access=await Promise.race([
      checkAccess({senderId:frame.body.from.userid,isGroup:false,account,frame,probeOnly:true}),
      new Promise((_,reject)=>{timer=setTimeout(()=>reject(new Error('access timeout')),timeoutMs);}),
    ]);
    const policy=account.config?.dmPolicy ?? 'open';
    content=access.allowed ? CAPABILITIES : policy==='pairing' ? PAIRING_HINT : '当前机器人未开放你的访问权限，请联系管理员。';
  } catch {
    content='暂时无法核实访问权限，请稍后重试或联系管理员。';
  } finally { clearTimeout(timer); }
  await reply(content);
}

function batchContext(batch,text) {
  return `已通过可信附件入口接收邮件名单，批次：${batch.batch_id}。\n接收结果：${batch.message || '已接收'}\n用户对这份附件的原始要求：\n${text}\n请结合该批次和用户要求处理。只使用本人的业务权限；文件接收不代表已生成建议、登记线索或保存草稿。保存草稿前仍需用户审核和原有确认流程，邮件由用户手动发送。`;
}

export function createAttachmentIntake({now=Date.now,ttlMs=10*60*1000,maxPending=1000}={}) {
  // Bounded process-local summaries only; no file paths, bodies, or pairing credentials.
  const pending=new Map();
  return ({accountId,actor,sessionKey,text='',mailBatch=null,hasMedia=false}) => {
    const time=now();
    for (const [key,item] of pending) if (item.expires<=time) pending.delete(key);
    const key=JSON.stringify([accountId,actor,sessionKey]);
    if (!accountId || !actor || !sessionKey) return mailBatch ? {reply:'无法核实附件所属会话，请重新上传。'} : null;
    if (text.trim()==='取消附件') { pending.delete(key);return {reply:'已取消本会话待处理附件；已接收的批次记录保留，未生成或发送邮件。'}; }
    if (mailBatch) {
      const replacing=pending.has(key);
      pending.delete(key);
      if (mailBatch.error || !mailBatch.batch_id) return {reply:mailBatch.message || '附件接收未完成，请重新上传。'};
      const batch={batch_id:mailBatch.batch_id,message:mailBatch.message};
      if (text.trim()) return {text:batchContext(batch,text)};
      if (pending.size>=maxPending) pending.delete(pending.keys().next().value);
      pending.set(key,{batch,expires:time+ttlMs});
      return {reply:`${mailBatch.message || '名单已接收。'}${replacing?'\n本会话待处理附件已替换为这份名单，旧批次记录保留。':''}\n请在10分钟内继续发送这份名单的处理要求，例如：“只处理美国客户，准备开发信并给我预览”。也可以引用文件发送要求。\n当前尚未启动邮件建议生成，也未保存或发送邮件；发送“取消附件”可取消关联。`};
    }
    if (text.trim()==='取消') pending.delete(key);
    if (hasMedia || !text.trim() || CONTROL.test(text.trim()) || classifyEntry({text})) return null;
    const item=pending.get(key);
    if (!item) return null;
    pending.delete(key);
    return {text:batchContext(item.batch,text)};
  };
}
export const attachmentIntake=createAttachmentIntake();
