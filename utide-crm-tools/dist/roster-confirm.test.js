import { describe, it, expect, vi, afterEach } from 'vitest';
import { mkdtemp, writeFile, rm, readFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import entry from './index.js';
const ctx = { agentId: 'wecom-crm', messageChannel: 'wecom', agentAccountId: 'default',
    requesterSenderId: 'QiGang', sessionKey: 'agent:wecom-crm:wecom:direct:qigang' };
const TOKEN = 'ri.' + 'a'.repeat(32);
const BATCH = 'MI-20261117-000007';
async function setup() {
    const dir = await mkdtemp(join(tmpdir(), 'utide-roster-'));
    const previous = process.env.UTIDE_SAVE_GRANT_DIR;
    process.env.UTIDE_SAVE_GRANT_DIR = dir;
    const key = join(dir, 'bridge.key');
    await writeFile(key, 'test-key');
    const { ConversationStore } = await import('../conversation.mjs');
    const store = new ConversationStore();
    const who = { actor: 'QiGang', session: ctx.sessionKey, account: 'default', agent: 'wecom-crm' };
    store.bind({ ...who, chatId: 'QiGang', task: 'roster-task', request: '把这14家录到邮件模块' });
    return { dir, previous, key, store, who };
}
async function teardown(dir, previous) {
    await rm(dir, { recursive: true, force: true });
    if (previous === undefined)
        delete process.env.UTIDE_SAVE_GRANT_DIR;
    else
        process.env.UTIDE_SAVE_GRANT_DIR = previous;
}
async function tool(config, context = ctx, index = 4) {
    const factories = [];
    await entry.register({ pluginConfig: config, registerTool: (factory) => factories.push(factory) });
    const names = ['utide_search_customers', 'utide_search_contacts', 'utide_search_ai_customers',
        'utide_sales_intake', 'utide_agent_command'];
    return factories.map(factory => factory(context)).find(value => value.name === names[index]);
}
const previewResult = () => ({ type: 'result', state: 'roster_preview', confirmation_token: TOKEN,
    batch_code: BATCH, scope_hash: 'b'.repeat(64),
    expires_at: new Date(Date.now() + 30 * 60 * 1000).toISOString(),
    preview: { summary: { objects_new: 14, objects_reuse: 0, contacts_total: 16,
            rows_needs_review: 0, rows_failed: 0, rows_total: 14 } } });
describe('roster confirmation binding', () => {
    afterEach(() => vi.unstubAllGlobals());
    it('keeps the real token out of the model context and binds it to the channel question', async () => {
        const { dir, previous, key, store, who } = await setup();
        try {
            const fetcher = vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => previewResult() });
            vi.stubGlobal('fetch', fetcher);
            const command = await tool({ apiOrigin: 'http://synthetic-api:8000', bridgeKeyPath: key });
            const result = await command.execute('preview', { prospect_action: { action: 'import_preview',
                    file_id: '11111111-1111-4111-8111-111111111111' } });
            const text = result.content[0].text;
            expect(text).not.toContain(TOKEN);
            expect(text).not.toContain('ri.');
            const parsed = JSON.parse(text);
            expect(parsed.confirmation_ref).toBe(BATCH);
            expect(parsed.confirmation_binding).toBe('channel_question');
            const question = store.read(who).question;
            expect(question.rosterBatch).toBe(BATCH);
            expect(question.options).toEqual(['确认导入', '取消']);
            expect(JSON.stringify(question)).not.toContain(TOKEN);
        }
        finally {
            await teardown(dir, previous);
        }
    });
    it('submits the stored token after the user answered, without the model supplying it', async () => {
        const { dir, previous, key, store, who } = await setup();
        try {
            const fetcher = vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => previewResult() });
            vi.stubGlobal('fetch', fetcher);
            const config = { apiOrigin: 'http://synthetic-api:8000', bridgeKeyPath: key };
            await (await tool(config)).execute('preview', { prospect_action: { action: 'import_preview',
                    file_id: '11111111-1111-4111-8111-111111111111' } });
            await store.deliver(who, async () => { });
            store.answer(who, '1');
            fetcher.mockResolvedValue({ ok: true, status: 200, json: async () => ({ type: 'result',
                    state: 'roster_imported', batch_code: BATCH, counts: { created: 14, failed: 0 } }) });
            const result = await tool(config).then(command => command.execute('confirm', { prospect_action: { action: 'import_confirm', import_batch_id: BATCH } }));
            expect(result.isError).toBe(false);
            expect(fetcher).toHaveBeenCalledTimes(2);
            const body = JSON.parse(fetcher.mock.calls[1][1].body);
            expect(body).toEqual({ confirmation_token: TOKEN });
            expect(fetcher.mock.calls[1][1].body).not.toContain('import_batch_id');
            // A repeated confirmation returns the original result and writes nothing new.
            fetcher.mockResolvedValue({ ok: true, status: 200, json: async () => ({ type: 'result',
                    state: 'already_imported', batch_code: BATCH, result: { counts: { created: 14 } } }) });
            const replay = await tool(config).then(command => command.execute('confirm', { prospect_action: { action: 'import_confirm', import_batch_id: BATCH } }));
            expect(replay.isError).toBe(false);
            expect(fetcher).toHaveBeenCalledTimes(3);
            expect(JSON.parse(fetcher.mock.calls[2][1].body)).toEqual({ confirmation_token: TOKEN });
        }
        finally {
            await teardown(dir, previous);
        }
    });
    it('refuses a model-supplied or masked token on the roster path', async () => {
        const { dir, previous, key } = await setup();
        try {
            const fetcher = vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => previewResult() });
            vi.stubGlobal('fetch', fetcher);
            const config = { apiOrigin: 'http://synthetic-api:8000', bridgeKeyPath: key };
            await (await tool(config)).execute('preview', { prospect_action: { action: 'import_preview',
                    file_id: '11111111-1111-4111-8111-111111111111' } });
            const { ConversationStore } = await import('../conversation.mjs');
            const store = new ConversationStore();
            const who = { actor: 'QiGang', session: ctx.sessionKey, account: 'default', agent: 'wecom-crm' };
            await store.deliver(who, async () => { });
            store.answer(who, '1');
            const masked = await (await tool(config)).execute('confirm', { confirmation_token: '***' });
            expect(masked.isError).toBe(true);
            expect(masked.content[0].text).toContain('invalid_confirmation_format');
            const mixed = await (await tool(config)).execute('confirm', { prospect_action: { action: 'import_confirm',
                    import_batch_id: BATCH }, confirmation_token: TOKEN });
            expect(mixed.isError).toBe(true);
            expect(mixed.content[0].text).toContain('confirmation_blocked');
            expect(fetcher).toHaveBeenCalledTimes(1);
        }
        finally {
            await teardown(dir, previous);
        }
    });
    it('refuses when there is no bound preview, the batch is unknown or another session asks', async () => {
        const { dir, previous, key, store, who } = await setup();
        try {
            const fetcher = vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => previewResult() });
            vi.stubGlobal('fetch', fetcher);
            const config = { apiOrigin: 'http://synthetic-api:8000', bridgeKeyPath: key };
            const before = await (await tool(config)).execute('confirm', { prospect_action: { action: 'import_confirm', import_batch_id: BATCH } });
            expect(before.isError).toBe(true);
            expect(before.content[0].text).toContain('confirmation_blocked');
            await (await tool(config)).execute('preview', { prospect_action: { action: 'import_preview',
                    file_id: '11111111-1111-4111-8111-111111111111' } });
            await store.deliver(who, async () => { });
            store.answer(who, '1');
            const unknown = await (await tool(config)).execute('confirm', { prospect_action: { action: 'import_confirm', import_batch_id: 'MI-20261117-000099' } });
            expect(unknown.isError).toBe(true);
            const other = { ...ctx, requesterSenderId: 'LiLei', sessionKey: 'agent:wecom-crm:wecom:direct:lilei' };
            const foreign = await tool(config, other).then(command => command.execute('confirm', { prospect_action: { action: 'import_confirm', import_batch_id: BATCH } }));
            expect(foreign.isError).toBe(true);
            expect(fetcher).toHaveBeenCalledTimes(1);
        }
        finally {
            await teardown(dir, previous);
        }
    });
    it('refuses without an answered question and after the preview expired', async () => {
        const { dir, previous, key, store, who } = await setup();
        try {
            const fetcher = vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => previewResult() });
            vi.stubGlobal('fetch', fetcher);
            const config = { apiOrigin: 'http://synthetic-api:8000', bridgeKeyPath: key };
            await (await tool(config)).execute('preview', { prospect_action: { action: 'import_preview',
                    file_id: '11111111-1111-4111-8111-111111111111' } });
            await store.deliver(who, async () => { });
            const waiting = await (await tool(config)).execute('confirm', { prospect_action: { action: 'import_confirm', import_batch_id: BATCH } });
            expect(waiting.isError).toBe(true);
            store.answer(who, '取消');
            const refused = await (await tool(config)).execute('confirm', { prospect_action: { action: 'import_confirm', import_batch_id: BATCH } });
            expect(refused.isError).toBe(true);
            expect(fetcher).toHaveBeenCalledTimes(1);
        }
        finally {
            await teardown(dir, previous);
        }
    });
    it('voids the binding on cancel and keeps confirmation idempotent after success', async () => {
        const { dir, previous, key, store, who } = await setup();
        try {
            const fetcher = vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => previewResult() });
            vi.stubGlobal('fetch', fetcher);
            const config = { apiOrigin: 'http://synthetic-api:8000', bridgeKeyPath: key };
            await (await tool(config)).execute('preview', { prospect_action: { action: 'import_preview',
                    file_id: '11111111-1111-4111-8111-111111111111' } });
            await store.deliver(who, async () => { });
            store.answer(who, '取消');
            fetcher.mockResolvedValue({ ok: true, status: 200, json: async () => ({ type: 'result',
                    state: 'roster_cancelled', batch_code: BATCH }) });
            const cancelled = await (await tool(config)).execute('cancel', { prospect_action: { action: 'import_cancel', import_batch_id: BATCH } });
            expect(cancelled.isError).toBe(false);
            const afterCancel = await (await tool(config)).execute('confirm', { prospect_action: { action: 'import_confirm', import_batch_id: BATCH } });
            expect(afterCancel.isError).toBe(true);
            expect(fetcher).toHaveBeenCalledTimes(2);
        }
        finally {
            await teardown(dir, previous);
        }
    });
    it('rejects a tampered confirmation record instead of submitting its token', async () => {
        const { dir, previous, key, store, who } = await setup();
        try {
            const fetcher = vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => previewResult() });
            vi.stubGlobal('fetch', fetcher);
            const config = { apiOrigin: 'http://synthetic-api:8000', bridgeKeyPath: key };
            await (await tool(config)).execute('preview', { prospect_action: { action: 'import_preview',
                    file_id: '11111111-1111-4111-8111-111111111111' } });
            await store.deliver(who, async () => { });
            store.answer(who, '确认导入');
            const { createHash } = await import('node:crypto');
            const name = createHash('sha256').update(JSON.stringify([who.actor, who.session, who.account, who.agent])).digest('hex') + '.json';
            const target = join(dir, 'roster-review', name);
            const record = JSON.parse(await readFile(target, 'utf8'));
            record.body.previews[BATCH].token = 'ri.' + 'f'.repeat(32);
            await writeFile(target, JSON.stringify(record));
            const result = await (await tool(config)).execute('confirm', { prospect_action: { action: 'import_confirm', import_batch_id: BATCH } });
            expect(result.isError).toBe(true);
            expect(fetcher).toHaveBeenCalledTimes(1);
        }
        finally {
            await teardown(dir, previous);
        }
    });
});
