// Deterministic save-intent classification, applied by the trusted channel to the ORIGINAL
// user message. The model must never declare its own authorization: an intent grant is only
// produced here, from text that came from the user, before any model rewriting.
// Returns 'save' | 'no_save' | null. null means "not a draft generation/modification request".

const GENERATE_MAIL = /(?:写|生成|起草|准备|创建|做|拟|弄|来|给)?\s*(?:一?封|一份|一封|个)?\s*(?:邮件|开发信|推销信|回信|回复信|询盘回复|跟进邮件|会议总结|草稿|正文)/;
const GENERATE_VERB = /(?:帮我|请|给我|想要?|需要|麻烦)?\s*(?:写|生成|起草|准备|创建|拟(?:一)?(?:下|封|份)?|做一?下|来一?封|整(?:一)?理成)/;
const MODIFY_MAIL = /(?:修改|改(?:一)?(?:下|改)?|改写|重写|调整|缩短|改短|精简|润色|更新)(?:一)?(?:下|封|份)?\s*(?:邮件|开发信|正文|草稿|主题|内容)?/;
const MAIL_SUBJECT = /(?:邮件|开发信|推销信|回信|回复|询盘|草稿|正文|主题)/;
const BATCH_HINT = /(?:根据|按照|用|基于)?\s*(?:这|该|上|本)?\s*(?:份|个|张)?\s*(?:名单|表格|xlsx|XLSX|附件|批量|这些公司|上述公司|六家公司|多家公司)/;
const OPT_OUT = /(?:不要|不用|别|勿|无需|不|仅|只)\s*(?:保存|存|写入|创建草稿|生成草稿|存草稿|保存草稿|写入邮箱)/;
const PREVIEW_ONLY = /(?:只|仅)\s*(?:展示|预览|给我看|看看|显示|要正文|出正文|输出正文|是正文)|先(?:给我)?(?:看看|展示|预览|看一?下)|先不(?:要|用)?(?:保存|存)|看一?下(?:再)?(?:说|决定)/;
const SAVE_EXPLICIT = /(?:保存|存)(?:到|进|至)?(?:我(?:的)?(?:邮箱|草稿箱))?|存草稿|保存草稿|写进草稿箱/;
// Investigation or CRM work never authorizes draft saving.
const RESEARCH_ONLY = /(?:调查|调研|查一?下|搜索|搜一下|找(?:一)?下|核实|看看这家|了解(?:一)?下)(?!.*(?:邮件|开发信|草稿))/;

function clean(text) {
  return String(text || '').replace(/\s+/g, ' ').trim().slice(0, 2000);
}

export function classifySaveIntent(text, {batchActive = false} = {}) {
  const value = clean(text);
  if (!value) return null;
  // Explicit opt-out wins, including "先给我看看" and "不要保存".
  if (OPT_OUT.test(value) || PREVIEW_ONLY.test(value)) return 'no_save';
  const mentionsMail = MAIL_SUBJECT.test(value);
  const batch = BATCH_HINT.test(value);
  // A bare modification verb ("改短一点") counts only while this session owns a batch.
  if (batchActive && MODIFY_MAIL.test(value)) return 'save';
  const generate = GENERATE_VERB.test(value) && (mentionsMail || batch);
  const modify = MODIFY_MAIL.test(value) && (mentionsMail || batch);
  if (!generate && !modify) {
    if (SAVE_EXPLICIT.test(value) && mentionsMail) return 'save';
    if (GENERATE_MAIL.test(value) && GENERATE_VERB.test(value)) return 'save';
    return null;
  }
  if (RESEARCH_ONLY.test(value) && !mentionsMail) return null;
  return 'save';
}

// New attachment, new task: never inherit the previous company or batch.
export function isNewTaskBoundary(text) {
  const value = clean(text);
  return /^(?:新任务|另外|另一个(?:问题|任务)|重新开始|取消附件)/.test(value)
    || /这份(?:名单|表格|附件)/.test(value);
}
