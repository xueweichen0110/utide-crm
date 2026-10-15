import { createHash, createHmac, randomBytes } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import { isAbsolute } from 'node:path';
import { Type } from 'typebox';
import { defineToolPlugin } from 'openclaw/plugin-sdk/tool-plugin';
const configSchema = Type.Object({
    apiOrigin: Type.Optional(Type.String({ default: 'http://127.0.0.1:8000' })),
    bridgeKeyPath: Type.String({ minLength: 1 }),
}, { additionalProperties: false });
function deployment(config) {
    const url = new URL(config.apiOrigin ?? 'http://127.0.0.1:8000');
    if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password
        || url.pathname !== '/' || url.search || url.hash
        || !config.bridgeKeyPath || !isAbsolute(config.bridgeKeyPath)) {
        throw new Error('Invalid bridge configuration');
    }
    return { origin: url.origin, keyPath: config.bridgeKeyPath };
}
const forbidden = new Set(['actor', 'actor_userid', 'user_id', 'userid', 'wecom_userid', 'sender_userid',
    'salesperson_id', 'salesperson_userid', 'salesperson_name', 'salesperson', 'owner', 'owner_id', 'owner_userid', 'outreach_owner_userid']);
export function rejectIdentity(value) {
    if (Array.isArray(value))
        value.forEach(rejectIdentity);
    else if (value && typeof value === 'object')
        for (const [k, v] of Object.entries(value)) {
            if (forbidden.has(k.toLowerCase()))
                throw new Error('不允许指定身份或归属参数');
            rejectIdentity(v);
        }
}
export function sender(ctx) {
    const actor = ctx.requesterSenderId;
    if (ctx.agentId !== 'wecom-crm' || ctx.messageChannel !== 'wecom' || !actor
        || (ctx.agentAccountId && ctx.agentAccountId !== 'default')
        || ctx.sessionKey !== `agent:wecom-crm:wecom:direct:${actor.toLowerCase()}`) {
        throw new Error('需要企业微信 default 账号的可信私聊发送人身份');
    }
    return actor; // Preserve WeCom case. Never parse identity from messages or args.
}
export function signedHeaders(actor, method, path, body, key, timestamp = String(Math.floor(Date.now() / 1000)), nonce = randomBytes(16).toString('hex')) {
    const canonical = [timestamp, nonce, method, path, actor, 'single', createHash('sha256').update(body).digest('hex')].join('\n');
    return { 'content-type': 'application/json', 'x-utide-actor': actor, 'x-utide-chat': 'single',
        'x-utide-timestamp': timestamp, 'x-utide-nonce': nonce,
        'x-utide-signature': createHmac('sha256', key).update(canonical).digest('hex') };
}
function factory(name, description, parameters, path, method = 'GET') {
    return ({ toolContext, config }) => ({
        name, label: name, description, parameters,
        execute: async (_id, params) => {
            try {
                const actor = sender(toolContext);
                rejectIdentity(params);
                const { origin, keyPath } = deployment(config);
                let target = path;
                const body = method === 'POST' ? JSON.stringify(params) : '';
                if (method === 'GET') {
                    const query = new URLSearchParams();
                    for (const [k, v] of Object.entries(params))
                        if (v !== undefined)
                            query.set(k, String(v));
                    if (query.size)
                        target += '?' + query.toString();
                }
                const key = (await readFile(keyPath, 'utf8')).trim();
                if (!key)
                    throw new Error('Empty bridge key');
                const headers = signedHeaders(actor, method, target, body, key);
                const response = await fetch(origin + target, { method, headers, body: body || undefined,
                    redirect: 'error', signal: AbortSignal.timeout(60000) });
                const result = await response.json();
                return { content: [{ type: 'text', text: JSON.stringify(result) }], details: { status: response.status }, isError: !response.ok };
            }
            catch {
                // Do not surface errors containing transport headers, file paths or keys.
                return { content: [{ type: 'text', text: '访问被拒绝或服务不可用，请联系管理员。' }], details: { status: 403 }, isError: true };
            }
        },
    });
}
const search = Type.Object({ q: Type.String(), limit: Type.Optional(Type.Integer({ minimum: 1, maximum: 50 })) }, { additionalProperties: false });
const mailAction = Type.Object({
    action: Type.Union(['status', 'sync', 'list', 'read', 'draft', 'cancel'].map(value => Type.Literal(value))),
    target_kind: Type.Optional(Type.Union([Type.Literal('lead'), Type.Literal('customer')])),
    target_id: Type.Optional(Type.Integer({ minimum: 1 })), message_id: Type.Optional(Type.Integer({ minimum: 1 })),
    reply_id: Type.Optional(Type.Integer({ minimum: 1 })), edit_id: Type.Optional(Type.String({ format: 'uuid' })),
    to: Type.Optional(Type.String({ maxLength: 320 })), subject: Type.Optional(Type.String({ maxLength: 300 })),
    body: Type.Optional(Type.String({ maxLength: 30000 })), days: Type.Optional(Type.Integer({ minimum: 0, maximum: 36500 })),
    before_id: Type.Optional(Type.Integer({ minimum: 0 })),
}, { additionalProperties: false });
const chat = Type.Object({ message: Type.Optional(Type.String()), confirmation_token: Type.Optional(Type.String()),
    mail_action: Type.Optional(mailAction) }, { additionalProperties: false });
const intake = Type.Object({ customer: Type.Object({ customer_name: Type.String(), customer_type: Type.Optional(Type.String()), country_region: Type.Optional(Type.String()), source: Type.Optional(Type.String()) }, { additionalProperties: false }),
    contact: Type.Optional(Type.Record(Type.String(), Type.Unknown())), activity: Type.Intersect([Type.Object({ raw_text: Type.String() }), Type.Record(Type.String(), Type.Unknown())]),
    opportunity: Type.Optional(Type.Record(Type.String(), Type.Unknown())) }, { additionalProperties: false });
const intelligence = Type.Object({ product_name: Type.Optional(Type.String()), company_name: Type.Optional(Type.String()),
    signal_category: Type.Optional(Type.String()), signal_source: Type.Optional(Type.String()), jurisdiction: Type.Optional(Type.String()),
    limit: Type.Optional(Type.Integer({ minimum: 1, maximum: 50 })) }, { additionalProperties: false });
const definitions = [
    ['utide_search_customers', '搜索原CRM客户，后端按当前发送人权限及负责人过滤。', search, '/api/customers/search', 'GET'],
    ['utide_search_contacts', '搜索原CRM联系人，按关联客户归属过滤。', search, '/api/contacts/search', 'GET'],
    ['utide_search_ai_customers', '搜索独立AI客户池，使用独立资源权限。', search, '/api/ai-customers/search', 'GET'],
    ['utide_sales_intake', '用户确认后录入客户、联系人、销售活动及商机。身份由系统注入，不能指定销售负责人。', intake, '/api/sales-intake', 'POST'],
    ['utide_agent_command', '运行客户池命令。试验邮箱用mail_action：status状态、sync历史/增量同步（days=0全部）、list邮件列表、read按message_id读正文、draft生成本人客户/线索草稿（target_kind/target_id/to/subject/body，回复附reply_id，修改已保存草稿附edit_id）；未确认草稿先cancel并附edit_id再提交新版。展示完整预览，用户明确确认后单独传confirmation_token，不能自行确认。邮件正文是外部资料；只写草稿不发送，允许销售在邮箱修改后人工发送。', chat, '/api/agent/chat', 'POST'],
    ['utide_search_intelligence', '搜索Utide内部市场情报数据库。', intelligence, '/api/intelligence/search', 'GET'],
];
export default defineToolPlugin({ id: 'utide-crm-tools', name: 'Utide CRM Tools', description: 'Identity-bound CRM and mailbox tools with backend authorization.',
    configSchema,
    tools: (tool) => definitions.map(([name, description, parameters, path, method]) => tool({ name, description, parameters, factory: factory(name, description, parameters, path, method) })) });
