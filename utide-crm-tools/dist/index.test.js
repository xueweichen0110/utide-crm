import { describe, it, expect, vi, afterEach } from 'vitest';
import { mkdtemp, writeFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { getToolPluginMetadata } from 'openclaw/plugin-sdk/tool-plugin';
import entry, { sender, rejectIdentity, signedHeaders } from './index.js';
const ctx = { agentId: 'wecom-crm', messageChannel: 'wecom', agentAccountId: 'default', requesterSenderId: 'QiGang', sessionKey: 'agent:wecom-crm:wecom:direct:qigang' };
describe('trusted identity', () => {
    it('declares six protected tools', () => expect(getToolPluginMetadata(entry)?.tools).toHaveLength(6));
    it('preserves trusted sender case', () => expect(sender(ctx)).toBe('QiGang'));
    it.each([{ requesterSenderId: undefined }, { agentId: 'main' }, { messageChannel: 'webchat' }, { agentAccountId: 'other' },
        { sessionKey: 'agent:wecom-crm:wecom:group:qigang' }, { sessionKey: 'agent:wecom-crm:wecom:direct:cxw' }])('rejects untrusted contexts %j', change => expect(() => sender({ ...ctx, ...change })).toThrow());
    it.each([{ actor: { wecom_userid: 'cxw' } }, { user_id: 'cxw' }, { activity: { salesperson_id: 'cxw' } }, { customer: { outreach_owner_userid: 'QiGang' } }])('rejects identity claims %j', p => expect(() => rejectIdentity(p)).toThrow());
    it('allows ordinary business fields', () => expect(() => rejectIdentity({ customer: { customer_name: 'Example' }, activity: { summary: 'test' } })).not.toThrow());
    it('signature binds actor, path and body', () => {
        const sign = (actor, path, body) => signedHeaders(actor, 'POST', path, body, 'test-key', '123', '0'.repeat(32))['x-utide-signature'];
        expect(sign('cxw', '/a', '{}')).not.toBe(sign('QiGang', '/a', '{}'));
        expect(sign('cxw', '/a', '{}')).not.toBe(sign('cxw', '/b', '{}'));
        expect(sign('cxw', '/a', '{}')).not.toBe(sign('cxw', '/a', '{"x":1}'));
    });
});
describe('deployment configuration', () => {
    afterEach(() => vi.unstubAllGlobals());
    async function tool(config) {
        const factories = [];
        await entry.register({ pluginConfig: config, registerTool: (factory) => factories.push(factory) });
        return factories[0](ctx);
    }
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
