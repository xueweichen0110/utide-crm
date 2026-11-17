import { describe, it, expect, vi, afterEach } from 'vitest';
import { mkdtemp, writeFile, rm, mkdir } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createHmac } from 'node:crypto';
import { getToolPluginMetadata } from 'openclaw/plugin-sdk/tool-plugin';
import entry, { sender, rejectIdentity, signedHeaders } from './index.js';
const ctx = { agentId: 'wecom-crm', messageChannel: 'wecom', agentAccountId: 'default', requesterSenderId: 'QiGang', sessionKey: 'agent:wecom-crm:wecom:direct:qigang' };
describe('trusted identity', () => {
    it('declares protected tools including independent CRM preview and confirmation', () => {
        const tools = getToolPluginMetadata(entry)?.tools;
        expect(tools).toHaveLength(13);
        expect(tools?.some(tool => tool.name === 'utide_read_file')).toBe(true);
        expect(tools?.some(tool => tool.name === 'utide_crm_record_read')).toBe(true);
    });
    it('preserves trusted sender case', () => expect(sender(ctx)).toBe('QiGang'));
    it.each([{ requesterSenderId: undefined }, { agentId: 'main' }, { messageChannel: 'webchat' }, { agentAccountId: 'other' },
        { sessionKey: 'agent:wecom-crm:wecom:group:qigang' }, { sessionKey: 'agent:wecom-crm:wecom:direct:cxw' }])('rejects untrusted contexts %j', change => expect(() => sender({ ...ctx, ...change })).toThrow());
    it.each([{ actor: { wecom_userid: 'cxw' } }, { user_id: 'cxw' }, { activity: { salesperson_id: 'cxw' } }, { customer: { outreach_owner_userid: 'QiGang' } },
        { auto_save: true }, { grant: 'v1.x.y' }, { authorization: 'save' }, { intent: 'save' }, { skip_confirmation: true }, { include_company_only: true }])('rejects identity claims %j', p => expect(() => rejectIdentity(p)).toThrow());
    it('allows ordinary business fields', () => expect(() => rejectIdentity({ customer: { customer_name: 'Example' }, activity: { summary: 'test' } })).not.toThrow());
    it('signature binds actor, path and body', () => {
        const sign = (actor, path, body) => signedHeaders(actor, 'POST', path, body, 'test-key', '123', '0'.repeat(32))['x-utide-signature'];
        expect(sign('cxw', '/a', '{}')).not.toBe(sign('QiGang', '/a', '{}'));
        expect(sign('cxw', '/a', '{}')).not.toBe(sign('cxw', '/b', '{}'));
        expect(sign('cxw', '/a', '{}')).not.toBe(sign('cxw', '/a', '{"x":1}'));
    });
});
describe('deployment configuration', () => {
    it('forwards current channel send and context grants to the API without model supplied authority', async () => {
        const dir = await mkdtemp(join(tmpdir(), 'utide-send-headers-'));
        const previous = process.env.UTIDE_SAVE_GRANT_DIR;
        process.env.UTIDE_SAVE_GRANT_DIR = dir;
        try {
            const key = join(dir, 'bridge.key');
            await writeFile(key, 'test-key');
            const { grantFile } = await import('../save-grant.mjs');
            const tokens = {};
            for (const [folder, intent] of [['sending', 'send'], ['contexts', 'no_save']]) {
                await mkdir(join(dir, folder), { recursive: true });
                const payload = Buffer.from(JSON.stringify({ v: 1, actor: 'QiGang', session: ctx.sessionKey, task: 't', intent, jti: 'j', iat: Date.now(), exp: Date.now() + 600000 })).toString('base64url');
                tokens[folder] = `v1.${payload}.${createHmac('sha256', 'test-key').update(`utide-save-grant-v1\n${payload}`).digest('base64url')}`;
                await writeFile(grantFile(join(dir, folder), 'QiGang', ctx.sessionKey), JSON.stringify({ token: tokens[folder] }));
            }
            const scope = { draft_id: '11111111-1111-4111-8111-111111111111', raw_hash: 'read-hash', subject_hash: 'a'.repeat(64) };
            const claims = JSON.parse(Buffer.from(tokens.sending.split('.')[1], 'base64url').toString());
            const reviewPayload = Buffer.from(JSON.stringify({ ...claims, intent: 'send_review', scope })).toString('base64url');
            const reviewToken = `v1.${reviewPayload}.${createHmac('sha256', 'test-key').update(`utide-save-grant-v1\n${reviewPayload}`).digest('base64url')}`;
            const fetcher = vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => ({ type: 'result', state: 'accepted' }) })
                .mockResolvedValueOnce({ ok: true, status: 200, json: async () => ({ type: 'result', state: 'send_preview', review_token: reviewToken }) });
            vi.stubGlobal('fetch', fetcher);
            const command = await tool({ apiOrigin: 'http://api:8000', bridgeKeyPath: key }, ctx, 4);
            await command.execute('internal-preview', { mail_send_action: { action: 'preview', draft_id: scope.draft_id } });
            await command.execute('send', { mail_send_action: { action: 'send', send_id: '22222222-2222-4222-8222-222222222222' } });
            expect(fetcher).toHaveBeenCalledTimes(2);
            const headers = fetcher.mock.calls[1][1].headers;
            const bound = JSON.parse(Buffer.from(headers['x-utide-send-grant'].split('.')[1], 'base64url').toString());
            expect(bound.scope).toEqual(scope);
            expect(bound.jti).toBe(claims.jti);
            expect(headers['x-utide-context-grant']).toBe(tokens.contexts);
        }
        finally {
            if (previous === undefined)
                delete process.env.UTIDE_SAVE_GRANT_DIR;
            else
                process.env.UTIDE_SAVE_GRANT_DIR = previous;
            await rm(dir, { recursive: true, force: true });
        }
    });
    it.each(['single', 'batch'])('does not forward a new draft after a %s edit failure in the same signed turn', async (kind) => {
        const dir = await mkdtemp(join(tmpdir(), 'utide-stop-'));
        const previous = process.env.UTIDE_SAVE_GRANT_DIR;
        process.env.UTIDE_SAVE_GRANT_DIR = dir;
        try {
            const key = join(dir, 'bridge.key');
            await writeFile(key, 'test-key');
            const { grantFile } = await import('../save-grant.mjs');
            const payload = Buffer.from(JSON.stringify({ v: 1, actor: 'QiGang', session: ctx.sessionKey, task: 'task', intent: 'save', iat: Date.now(), exp: Date.now() + 600000 })).toString('base64url');
            const token = `v1.${payload}.${createHmac('sha256', 'test-key').update(`utide-save-grant-v1\n${payload}`).digest('base64url')}`;
            await writeFile(grantFile(dir, 'QiGang', ctx.sessionKey), JSON.stringify({ token }));
            const fetcher = vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => ({ type: 'error', state: 'failed', error_code: 'draft_ambiguous', draft_id: 'original' }) });
            vi.stubGlobal('fetch', fetcher);
            const command = await tool({ apiOrigin: 'http://api:8000', bridgeKeyPath: key }, ctx, 4);
            await command.execute('edit', kind === 'single' ? { mail_action: { action: 'draft', edit_id: 'original', subject: 's', body: 'b' } } :
                { mail_batch_action: { action: 'edit', batch_id: 'batch', item_id: 7, version: 1, subject: 's', body: 'b' } });
            expect(fetcher.mock.calls[0][1].headers['x-utide-grant']).toBe(token);
            const denied = await command.execute('fallback', { mail_action: { action: 'draft', subject: 's', body: 'b' } });
            expect(fetcher).toHaveBeenCalledTimes(1);
            expect(denied.content[0].text).toContain('turn_stopped');
            fetcher.mockResolvedValueOnce({ ok: true, status: 200, json: async () => ({ type: 'result', state: 'draft_read' }) });
            await command.execute('read-current', { mail_action: { action: 'draft_read', edit_id: 'original' } });
            expect(fetcher).toHaveBeenCalledTimes(2);
            expect(fetcher.mock.calls[1][1].headers['x-utide-grant']).toBe(token);
        }
        finally {
            await rm(dir, { recursive: true, force: true });
            if (previous === undefined)
                delete process.env.UTIDE_SAVE_GRANT_DIR;
            else
                process.env.UTIDE_SAVE_GRANT_DIR = previous;
        }
    });
    it('registers opt-in batch bypass policy without affecting other agents', async () => {
        let hook;
        await entry.register({ pluginConfig: { batchResearchGuardAgents: ['wecom-crm'] }, registerTool: () => { },
            on: (name, fn) => { if (name === 'before_tool_call')
                hook = fn; } });
        expect(hook).toBeTypeOf('function');
        expect(await hook({ toolName: 'exec' }, { agentId: 'main' })).toBeUndefined();
        expect(await hook({ toolName: 'utide_agent_command' }, { agentId: 'wecom-crm' })).toBeUndefined();
        expect((await hook({ toolName: 'exec' }, { agentId: 'wecom-crm' })).block).toBe(true);
    });
    it('uses the signed current task envelope to block only active batch networking', async () => {
        const dir = await mkdtemp(join(tmpdir(), 'utide-context-'));
        const previous = process.env.UTIDE_SAVE_GRANT_DIR;
        process.env.UTIDE_SAVE_GRANT_DIR = dir;
        try {
            const key = join(dir, 'bridge.key');
            await writeFile(key, 'test-key');
            const { grantFile } = await import('../save-grant.mjs');
            const { mkdir } = await import('node:fs/promises');
            await mkdir(join(dir, 'contexts'));
            const save = async (task) => {
                const payload = Buffer.from(JSON.stringify({ actor: 'QiGang', session: ctx.sessionKey, task, intent: 'no_save', iat: Date.now(), exp: Date.now() + 600000 })).toString('base64url');
                const token = `v1.${payload}.${createHmac('sha256', 'test-key').update(`utide-save-grant-v1\n${payload}`).digest('base64url')}`;
                await writeFile(grantFile(join(dir, 'contexts'), 'QiGang', ctx.sessionKey), JSON.stringify({ token }));
            };
            let hook;
            await entry.register({ pluginConfig: { batchResearchGuardAgents: ['wecom-crm'], apiOrigin: 'http://api:8000', bridgeKeyPath: key },
                registerTool: () => { }, on: (_name, fn) => hook = fn });
            const trusted = { agentId: ctx.agentId, sessionKey: ctx.sessionKey, requester: { channel: 'wecom', accountId: 'default', senderId: 'QiGang' } };
            await save('session#1:11111111-1111-4111-8111-111111111111');
            expect((await hook({ toolName: 'exec' }, trusted)).block).toBe(true);
            await save('session#2');
            expect(await hook({ toolName: 'exec' }, trusted)).toBeUndefined();
        }
        finally {
            await rm(dir, { recursive: true, force: true });
            if (previous === undefined)
                delete process.env.UTIDE_SAVE_GRANT_DIR;
            else
                process.env.UTIDE_SAVE_GRANT_DIR = previous;
        }
    });
    it('documents mailbox-only drafts with an optional recipient and separate CRM registration', async () => {
        const factories = [];
        await entry.register({ pluginConfig: { apiOrigin: 'http://api:8000', bridgeKeyPath: join(process.cwd(), 'synthetic.key') }, registerTool: (factory) => factories.push(factory) });
        const command = factories.map(f => f(ctx)).find(t => t?.name === 'utide_agent_command');
        expect(command.description).toContain('不要求CRM销售身份');
        expect(command.description).toContain('收件人可留空');
    });
    afterEach(() => vi.unstubAllGlobals());
    it('queues a local question without an API call and blocks timeout CRM actions', async () => {
        const dir = await mkdtemp(join(tmpdir(), 'utide-choice-tool-'));
        const previous = process.env.UTIDE_SAVE_GRANT_DIR;
        process.env.UTIDE_SAVE_GRANT_DIR = dir;
        try {
            const { ConversationStore } = await import('../conversation.mjs');
            const store = new ConversationStore();
            const who = { actor: 'QiGang', session: ctx.sessionKey, account: 'default', agent: 'wecom-crm' };
            store.bind({ ...who, chatId: 'QiGang', task: ctx.sessionKey + '#1', intent: 'save', request: '帮我准备邮件' });
            const fetcher = vi.fn();
            vi.stubGlobal('fetch', fetcher);
            const key = join(dir, 'bridge.key');
            await writeFile(key, 'test-key');
            const { grantFile } = await import('../save-grant.mjs');
            const batch = '11111111-1111-4111-8111-111111111111';
            const payload = Buffer.from(JSON.stringify({ actor: 'QiGang', session: ctx.sessionKey,
                task: ctx.sessionKey + '#1:' + batch, intent: 'no_save', iat: Date.now(), exp: Date.now() + 600000 })).toString('base64url');
            const token = 'v1.' + payload + '.' + createHmac('sha256', 'test-key').update('utide-save-grant-v1\n' + payload).digest('base64url');
            await mkdir(join(dir, 'contexts'));
            await writeFile(grantFile(join(dir, 'contexts'), 'QiGang', ctx.sessionKey), JSON.stringify({ token }));
            const factories = [];
            await entry.register({ pluginConfig: { bridgeKeyPath: key }, registerTool: (factory) => factories.push(factory) });
            const command = factories.map(factory => factory(ctx)).find(value => value.name === 'utide_agent_command');
            const result = await command.execute('ask', { question_action: { kind: 'selection', question: '选择语言', context: '准备Acme邮件', options: ['英文', '中文'], recommended: 1 } });
            expect(result.content[0].text).toContain('awaiting_user');
            expect(fetcher).not.toHaveBeenCalled();
            expect(store.read(who).batchId).toBe(batch);
            const row = store.read(who);
            row.question.state = 'answered';
            row.automatic = true;
            store.bind(row);
            const denied = await command.execute('crm', { lead_action: { action: 'ensure', company_name: 'Acme' } });
            expect(denied.isError).toBe(true);
            expect(fetcher).not.toHaveBeenCalled();
        }
        finally {
            await rm(dir, { recursive: true, force: true });
            if (previous === undefined)
                delete process.env.UTIDE_SAVE_GRANT_DIR;
            else
                process.env.UTIDE_SAVE_GRANT_DIR = previous;
        }
    });
    it('blocks legacy direct CRM writes without a backend request', async () => {
        const fetcher = vi.fn();
        vi.stubGlobal('fetch', fetcher);
        const legacy = await tool({ apiOrigin: 'http://synthetic-api:8000', bridgeKeyPath: join(tmpdir(), 'unused.key') }, ctx, 3);
        const result = await legacy.execute('legacy', { customer: { customer_name: 'Synthetic' }, activity: { raw_text: 'Meeting' } });
        expect(result.isError).toBe(true);
        expect(fetcher).not.toHaveBeenCalled();
        expect(result.content[0].text).toContain('utide_crm_intake_preview');
    });
    it('requires a real answer to the stored CRM preview before making a confirm request', async () => {
        const dir = await mkdtemp(join(tmpdir(), 'utide-crm-confirm-'));
        const previous = process.env.UTIDE_SAVE_GRANT_DIR;
        process.env.UTIDE_SAVE_GRANT_DIR = dir;
        try {
            const key = join(dir, 'bridge.key');
            await writeFile(key, 'test-key');
            const config = { apiOrigin: 'http://synthetic-api:8000', bridgeKeyPath: key };
            const { ConversationStore } = await import('../conversation.mjs');
            const store = new ConversationStore(), who = { actor: 'QiGang', session: ctx.sessionKey, account: 'default', agent: 'wecom-crm' };
            store.bind({ ...who, chatId: 'QiGang', task: 'synthetic-task', request: '录入客户' });
            const fetcher = vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => ({ type: 'confirmation', confirmation_token: 'ci.synthetic', preview: { customer: { customer_name: 'Synthetic' } } }) });
            vi.stubGlobal('fetch', fetcher);
            const preview = await tool(config, ctx, 7), confirm = await tool(config, ctx, 8);
            await preview.execute('preview', { customer: { customer_name: 'Synthetic' } });
            const denied = await confirm.execute('self-confirm', { confirmation_token: 'ci.synthetic' });
            expect(denied.isError).toBe(true);
            expect(fetcher).toHaveBeenCalledTimes(1);
            await store.deliver(who, async () => { });
            store.answer(who, '1');
            fetcher.mockResolvedValue({ ok: true, status: 200, json: async () => ({ status: 'pg_saved' }) });
            await confirm.execute('human-confirm', { confirmation_token: 'ci.synthetic' });
            expect(fetcher).toHaveBeenCalledTimes(2);
        }
        finally {
            await rm(dir, { recursive: true, force: true });
            if (previous === undefined)
                delete process.env.UTIDE_SAVE_GRANT_DIR;
            else
                process.env.UTIDE_SAVE_GRANT_DIR = previous;
        }
    });
    it('only the delivered company-only choice injects the backend approval flag', async () => {
        const dir = await mkdtemp(join(tmpdir(), 'utide-company-only-'));
        const previous = process.env.UTIDE_SAVE_GRANT_DIR;
        process.env.UTIDE_SAVE_GRANT_DIR = dir;
        try {
            const key = join(dir, 'bridge.key');
            await writeFile(key, 'test-key');
            const config = { apiOrigin: 'http://synthetic-api:8000', bridgeKeyPath: key };
            const { ConversationStore } = await import('../conversation.mjs');
            const store = new ConversationStore(), who = { actor: 'QiGang', session: ctx.sessionKey, account: 'default', agent: 'wecom-crm' };
            store.bind({ ...who, chatId: 'QiGang', task: 'synthetic-task', request: '录入客户' });
            const fetcher = vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => ({ type: 'confirmation', confirmation_token: 'ci.company', review_state: 'confirmable', preview: { customer: { customer_name: 'Synthetic' } } }) });
            vi.stubGlobal('fetch', fetcher);
            await (await tool(config, ctx, 7)).execute('preview', { customer: { customer_name: 'Synthetic' } });
            const questionId = store.read(who).question.id;
            const command = await tool(config, ctx, 4);
            const blocked = await command.execute('replace', { question_action: { kind: 'confirmation', question: 'again', context: 'again', options: ['确认录入', '取消'] } });
            expect(blocked.isError).toBe(true);
            expect(store.read(who).question.id).toBe(questionId);
            await store.deliver(who, async () => { });
            expect(store.read(who).question.options).toEqual(['只录公司', '取消']);
            store.answer(who, '只录公司');
            fetcher.mockResolvedValue({ ok: true, status: 200, json: async () => ({ status: 'pg_saved' }) });
            await (await tool(config, ctx, 8)).execute('confirm', { confirmation_token: 'ci.company' });
            expect(JSON.parse(fetcher.mock.calls[1][1].body).include_company_only).toBe(true);
        }
        finally {
            await rm(dir, { recursive: true, force: true });
            if (previous === undefined)
                delete process.env.UTIDE_SAVE_GRANT_DIR;
            else
                process.env.UTIDE_SAVE_GRANT_DIR = previous;
        }
    });
    async function tool(config, context = ctx, index = 0) {
        const factories = [];
        await entry.register({ pluginConfig: config, registerTool: (factory) => factories.push(factory) });
        const names = ['utide_search_customers', 'utide_search_contacts', 'utide_search_ai_customers',
            'utide_sales_intake', 'utide_agent_command', 'utide_search_intelligence', 'utide_read_file', 'utide_crm_intake_preview', 'utide_crm_intake_confirm', 'utide_crm_batch_preview', 'utide_crm_batch_action'];
        return factories.map(factory => factory(context)).find(value => value.name === names[index]);
    }
    it('routes two trusted robot accounts with separate keys and never falls back on failure', async () => {
        const dir = await mkdtemp(join(tmpdir(), 'utide-routes-'));
        try {
            const testKey = join(dir, 'test.key'), prodKey = join(dir, 'prod.key');
            await writeFile(testKey, 'test-secret');
            await writeFile(prodKey, 'prod-secret');
            const config = { accountRoutes: {
                    default: { agentId: 'wecom-crm', apiOrigin: 'http://test-api:8000', bridgeKeyPath: testKey },
                    production: { agentId: 'wecom-crm-production', apiOrigin: 'http://prod-api:8000', bridgeKeyPath: prodKey },
                } };
            const prod = { ...ctx, agentId: 'wecom-crm-production', agentAccountId: 'production',
                sessionKey: 'agent:wecom-crm-production:wecom:direct:qigang' };
            const fetcher = vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => ({ results: [] }) });
            vi.stubGlobal('fetch', fetcher);
            for (const context of [ctx, prod]) {
                const search = await tool(config, context);
                expect((await search.execute('call', { q: 'test' })).isError).toBe(false);
            }
            expect(fetcher.mock.calls.map(c => new URL(c[0]).origin)).toEqual(['http://test-api:8000', 'http://prod-api:8000']);
            for (const [i, key] of ['test-secret', 'prod-secret'].entries()) {
                const [url, options] = fetcher.mock.calls[i];
                const h = options.headers;
                expect(h['x-utide-signature']).toBe(signedHeaders('QiGang', 'GET', new URL(url).pathname + new URL(url).search, '', key, h['x-utide-timestamp'], h['x-utide-nonce'])['x-utide-signature']);
            }
            fetcher.mockClear();
            fetcher.mockRejectedValue(new Error('private transport failure'));
            expect((await (await tool(config, prod)).execute('call', { q: 'test' })).isError).toBe(true);
            expect(fetcher).toHaveBeenCalledOnce();
            expect(fetcher.mock.calls[0][0]).toContain('http://prod-api:8000/');
            fetcher.mockClear();
            for (const change of [{ agentAccountId: undefined }, { agentAccountId: 'unknown' }, { agentId: 'wecom-crm' }]) {
                expect((await (await tool(config, { ...prod, ...change })).execute('call', { q: 'test' })).isError).toBe(true);
            }
            expect(fetcher).not.toHaveBeenCalled();
        }
        finally {
            await rm(dir, { recursive: true, force: true });
        }
    });
    it('advertises sales-lead actions and keeps legacy mail targets', async () => {
        const command = await tool({ apiOrigin: 'http://api:8000', bridgeKeyPath: '/test-key' }, ctx, 4);
        const schema = JSON.stringify(command.parameters);
        expect(schema).toContain('lead_action');
        expect(schema).toContain('business_lead');
        expect(schema).toContain('ensure');
        expect(command.description).toContain('lc.');
        expect(schema).toContain('mail_batch_action');
        expect(schema).toContain('review');
        expect(schema).toContain('batch_start');
        expect(schema).toContain('batch_status');
        expect(schema).toContain('company_start');
        expect(schema).toContain('company_status');
        expect(schema).toContain('company_step');
        expect(schema).toContain('business_purpose');
        expect(schema).toContain('assessment');
        expect(command.description).toContain('无需邮箱绑定');
        expect(command.description).toContain('GlobalBasic');
        expect(command.description).toContain('最多3家公司并行');
        expect(command.description).toContain('mb.');
    });
    it('preserves turn grants across research and multiple drafts, isolated by session and bridge key', async () => {
        const dir = await mkdtemp(join(tmpdir(), 'utide-grant-'));
        const previous = process.env.UTIDE_SAVE_GRANT_DIR;
        process.env.UTIDE_SAVE_GRANT_DIR = dir;
        try {
            const key = join(dir, 'bridge.key');
            await writeFile(key, 'test-key');
            const { grantFile } = await import('../save-grant.mjs');
            const fetcher = vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => ({ type: 'result' }) });
            vi.stubGlobal('fetch', fetcher);
            const command = await tool({ apiOrigin: 'http://api:8000', bridgeKeyPath: key }, ctx, 4);
            const header = async () => {
                fetcher.mockClear();
                await command.execute('call', { mail_action: { action: 'draft', subject: 's', body: 'b' } });
                return fetcher.mock.calls[0][1].headers['x-utide-grant'];
            };
            expect(await header()).toBeUndefined();
            const payload = Buffer.from(JSON.stringify({ v: 1, actor: 'QiGang', session: ctx.sessionKey, task: 'task', intent: 'save', iat: Date.now(), exp: Date.now() + 600000 })).toString('base64url');
            const token = `v1.${payload}.${createHmac('sha256', 'test-key').update(`utide-save-grant-v1\n${payload}`).digest('base64url')}`;
            await writeFile(grantFile(dir, 'QiGang', ctx.sessionKey), JSON.stringify({ token }), { mode: 0o600 });
            const searchTool = await tool({ apiOrigin: 'http://api:8000', bridgeKeyPath: key }, ctx, 0);
            await searchTool.execute('query', { q: 'Example' });
            await command.execute('status', { mail_action: { action: 'status' } });
            await command.execute('batch-status', { mail_batch_action: { action: 'status', batch_id: 'batch' } });
            for (const call of fetcher.mock.calls) {
                expect(call[1].headers['x-utide-grant']).toBeUndefined();
            }
            const first = await header();
            expect(first).toBe(token);
            expect(await header()).toBe(token);
            const { readGrant } = await import('../save-grant.mjs');
            expect(readGrant(dir, 'QiGang', 'other-session', 'test-key')).toBeNull();
            expect(readGrant(dir, 'QiGang', ctx.sessionKey, 'production-key')).toBeNull();
            await rm(dir, { recursive: true, force: true });
        }
        finally {
            if (previous === undefined)
                delete process.env.UTIDE_SAVE_GRANT_DIR;
            else
                process.env.UTIDE_SAVE_GRANT_DIR = previous;
        }
    });
    it('documents admin terminal binding and forwards the binding status command', async () => {
        const dir = await mkdtemp(join(tmpdir(), 'utide-binding-'));
        try {
            const key = join(dir, 'bridge.key');
            await writeFile(key, 'test-key');
            const fetcher = vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => ({ type: 'result' }) });
            vi.stubGlobal('fetch', fetcher);
            const command = await tool({ apiOrigin: 'http://api:8000', bridgeKeyPath: key }, ctx, 4);
            // Web binding is retired: the description must advertise the status command, not a web form.
            expect(command.description).toContain('查看我的邮箱连接状态');
            expect(command.description).not.toContain('配置我的邮箱');
            expect((await command.execute('call', { message: '查看我的邮箱连接状态' })).isError).toBe(false);
            expect(fetcher.mock.calls[0][0]).toBe('http://api:8000/api/agent/chat');
            expect(JSON.parse(fetcher.mock.calls[0][1].body)).toEqual({ message: '查看我的邮箱连接状态' });
        }
        finally {
            await rm(dir, { recursive: true, force: true });
        }
    });
    it('reports identity stage without leaking sender, session or exception data', async () => {
        const warning = vi.spyOn(console, 'warn').mockImplementation(() => { });
        const fetcher = vi.fn();
        vi.stubGlobal('fetch', fetcher);
        try {
            const search = await tool({ bridgeKeyPath: '/secret-key-path' }, { ...ctx, sessionKey: 'private-session-value' });
            const result = await search.execute('call', { q: 'private-query' });
            expect(result.details.stage).toBe('identity');
            expect(result.details.identityChecks.session).toBe(false);
            expect(fetcher).not.toHaveBeenCalled();
            const output = JSON.stringify([result, warning.mock.calls]);
            for (const secret of ['QiGang', 'private-session-value', 'private-query', '/secret-key-path'])
                expect(output).not.toContain(secret);
        }
        finally {
            warning.mockRestore();
        }
    });
    it('uses configured origin and key while refusing redirects', async () => {
        const dir = await mkdtemp(join(tmpdir(), 'utide-plugin-'));
        try {
            const key = join(dir, 'bridge.key');
            await writeFile(key, 'test-key');
            const fetcher = vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => ({ results: [] }) });
            vi.stubGlobal('fetch', fetcher);
            const search = await tool({ apiOrigin: 'http://api:8000', bridgeKeyPath: key });
            const result = await search.execute('call', { q: '中文 & test' });
            expect(result.isError).toBe(false);
            expect(fetcher).toHaveBeenCalledOnce();
            const [url, options] = fetcher.mock.calls[0];
            expect(url).toBe('http://api:8000/api/customers/search?q=%E4%B8%AD%E6%96%87+%26+test');
            expect(options.redirect).toBe('error');
            expect(options.headers['x-utide-actor']).toBe('QiGang');
            const headers = options.headers;
            expect(headers['x-utide-signature']).toBe(signedHeaders('QiGang', 'GET', new URL(url).pathname + new URL(url).search, '', 'test-key', headers['x-utide-timestamp'], headers['x-utide-nonce'])['x-utide-signature']);
        }
        finally {
            await rm(dir, { recursive: true, force: true });
        }
    });
    it.each([
        {}, { apiOrigin: 'file:///tmp', bridgeKeyPath: '/key' },
        { apiOrigin: 'http://user:password@api:8000', bridgeKeyPath: '/key' },
        { apiOrigin: 'http://api:8000/prefix', bridgeKeyPath: '/key' },
        { apiOrigin: 'http://api:8000?token=x', bridgeKeyPath: '/key' },
        { apiOrigin: 'http://api:8000', bridgeKeyPath: 'relative.key' },
    ])('rejects invalid deployment config without a request: %j', async (config) => {
        const fetcher = vi.fn();
        vi.stubGlobal('fetch', fetcher);
        const search = await tool(config);
        expect((await search.execute('call', { q: 'test' })).isError).toBe(true);
        expect(fetcher).not.toHaveBeenCalled();
    });
});
