import { describe, it, expect, beforeEach, afterEach } from 'vitest';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { ConversationStore } from '../conversation.mjs';
import { crmReviewAllows } from '../crm-review.mjs';
const who = { actor: 'u1', session: 's1', account: 'default', agent: 'wecom-crm', chatId: 'c1', task: 'task-1' };
const pages3 = ['第一页内容', '第二页内容', '第三页内容'];
let dir = '';
let store;
function fresh() {
    store = new ConversationStore(dir);
    store.bind({ ...who, request: '原始要求' });
    return store;
}
beforeEach(() => {
    dir = mkdtempSync(join(tmpdir(), 'utide-conv-'));
    fresh();
});
afterEach(() => {
    rmSync(dir, { recursive: true, force: true });
});
describe('paged CRM confirmation', () => {
    it('rejects a page larger than one WeCom message', () => {
        expect(() => store.ask(who, {
            kind: 'confirmation', question: '确认？', pages: ['x'.repeat(3001)], options: ['确认录入', '取消'],
        })).toThrow('invalid_pages');
    });
    it('rejects more than 20 pages', () => {
        expect(() => store.ask(who, {
            kind: 'confirmation', question: '确认？', pages: new Array(21).fill('页'), options: ['下一页', '取消'],
        })).toThrow('invalid_pages');
    });
    it('rejects an empty page', () => {
        expect(() => store.ask(who, {
            kind: 'confirmation', question: '确认？', pages: ['ok', '   '], options: ['下一页', '取消'],
        })).toThrow('invalid_pages');
    });
    it('delivers only the current page with a position footer', async () => {
        store.ask(who, { kind: 'confirmation', question: '确认？', pages: pages3, cursor: 0, rowsHash: 'h', options: ['下一页', '取消'] });
        const sent = [];
        await store.deliver(who, async (text) => { sent.push(text); });
        expect(sent).toHaveLength(1);
        expect(sent[0]).toContain('第一页内容');
        expect(sent[0]).toContain('1/3');
        expect(sent[0]).not.toContain('第二页内容');
        expect(store.read(who).question.state).toBe('waiting');
    });
    it('advances on 下一页 and rewrites options on the last page', async () => {
        store.ask(who, { kind: 'confirmation', question: '确认？', pages: pages3, cursor: 0, rowsHash: 'h', options: ['下一页', '取消'] });
        await store.deliver(who, async () => { });
        const second = store.answer(who, '下一页');
        expect(second.reply).toContain('第二页内容');
        expect(store.read(who).question.cursor).toBe(1);
        expect(store.read(who).question.options).toEqual(['下一页', '取消']);
        await store.deliver(who, async () => { });
        const third = store.answer(who, '下一页');
        expect(third.reply).toContain('第三页内容');
        expect(store.read(who).question.cursor).toBe(2);
        expect(store.read(who).question.options).toEqual(['确认录入', '取消']);
    });
    it('stops at the last page instead of wrapping', async () => {
        store.ask(who, { kind: 'confirmation', question: '确认？', pages: pages3, cursor: 2, options: ['确认录入', '取消'] });
        await store.deliver(who, async () => { });
        const again = store.answer(who, '下一页');
        expect(again.reply).toContain('已经是最后一页');
        expect(store.read(who).question.cursor).toBe(2);
    });
    it('refuses approval while later pages are unread', async () => {
        store.ask(who, { kind: 'confirmation', question: '确认？', pages: pages3, cursor: 0, rowsHash: 'h', options: ['下一页', '取消'] });
        await store.deliver(who, async () => { });
        const row = store.read(who);
        // Simulate a state where approval is offered before the user reached the end.
        row.question.options = ['确认录入', '取消'];
        store.write(row);
        const blocked = store.answer(who, '1');
        expect(blocked.reply).toContain('未查看');
        expect(store.read(who).question.answer).toBeUndefined();
        expect(store.read(who).question.state).toBe('waiting');
    });
    it('accepts approval after the last page', async () => {
        store.ask(who, { kind: 'confirmation', question: '确认？', pages: pages3, cursor: 2, rowsHash: 'h', options: ['确认录入', '取消'] });
        await store.deliver(who, async () => { });
        const done = store.answer(who, '1');
        expect(done.resume).toBeTruthy();
        expect(store.read(who).question.answer).toBe('确认录入');
        expect(store.read(who).question.state).toBe('answered');
    });
    it('cancels at any page without approving', () => {
        store.ask(who, { kind: 'confirmation', question: '确认？', pages: pages3, cursor: 1, options: ['下一页', '取消'] });
        const out = store.answer(who, '取消');
        expect(out.reply).toContain('已取消');
        expect(store.read(who).question.state).toBe('cancelled');
        expect(store.read(who).question.answer).toBeUndefined();
    });
    it('keeps legacy review questions working without pages', async () => {
        store.ask(who, { kind: 'confirmation', question: '确认？', context: '旧版完整预览', crmReview: true, options: ['确认录入', '取消'] });
        const sent = [];
        await store.deliver(who, async (text) => { sent.push(text); });
        expect(sent.join('')).toContain('旧版完整预览');
        expect(store.read(who).question.state).toBe('waiting');
    });
});
describe('crmReviewAllows paging guards', () => {
    const base = {
        target: 'batch-1', questionId: 'q1', task: 'task-1',
    };
    function active(overrides = {}) {
        return {
            task: 'task-1',
            question: {
                id: 'q1', kind: 'confirmation', answer: '确认录入', state: 'answered',
                rowsHash: 'hash-a', cursor: 2, deliveredCursor: 2, pages: ['a', 'b', 'c'], ...overrides,
            },
        };
    }
    it('allows a matching review that reached the last page', () => {
        expect(crmReviewAllows({ ...base, rowsHash: 'hash-a', pageCount: 3 }, active(), 'batch-1')).toBe(true);
    });
    it('rejects when the approved rows differ from the shown rows', () => {
        expect(crmReviewAllows({ ...base, rowsHash: 'hash-b', pageCount: 3 }, active(), 'batch-1')).toBe(false);
    });
    it('rejects when the user never reached the last page', () => {
        expect(crmReviewAllows({ ...base, rowsHash: 'hash-a', pageCount: 3 }, active({ cursor: 1 }), 'batch-1')).toBe(false);
    });
    it('still accepts legacy reviews without the new fields', () => {
        expect(crmReviewAllows({ ...base }, active({ rowsHash: undefined, pages: undefined }), 'batch-1')).toBe(true);
    });
});
describe('paged delivery must succeed before approval', () => {
    it('does not approve an undelivered last page after send failure', async () => {
        store.ask(who, { kind: 'confirmation', question: '确认？', pages: ['仅页'], cursor: 0, crmReview: true, options: ['确认录入', '取消'] });
        await expect(store.deliver(who, async () => { throw Error('synthetic send failed'); })).rejects.toThrow();
        const answer = store.answer(who, '1');
        expect(answer.resume).toBeUndefined();
        expect(store.read(who).question.state).not.toBe('answered');
    });
    it('direct confirmation text before last page remains a paging question', async () => {
        store.ask(who, { kind: 'confirmation', question: '确认？', pages: pages3, cursor: 0, options: ['下一页', '取消'] });
        await store.deliver(who, async () => { });
        const answer = store.answer(who, '确认录入');
        expect(answer.resume).toBeUndefined();
        expect(answer.reply).toContain('未查看');
    });
});
describe('CRM approval resume must not be self-blocked', () => {
    it('tells the model to call confirm when a review answer is a listed option', async () => {
        store.ask(who, { kind: 'confirmation', question: '确认？', context: '预览内容', crmReview: true, options: ['确认录入', '取消'] });
        await store.deliver(who, async () => { });
        const out = store.answer(who, '1');
        expect(out.text).toContain('请直接调用对应的确认工具');
        expect(out.text).not.toContain('不得据此产生发送或CRM写入授权');
    });
    it('keeps the prohibition for non-review questions', async () => {
        store.ask(who, { kind: 'selection', question: '选哪个？', context: '上下文', options: ['A', 'B'] });
        await store.deliver(who, async () => { });
        const out = store.answer(who, '1');
        expect(out.text).toContain('不得据此产生发送或CRM写入授权');
    });
    it('refuses to replace a delivered review question with a plain question', async () => {
        store.ask(who, { kind: 'confirmation', question: '确认？', context: '预览内容', crmReview: true, options: ['确认录入', '取消'] });
        await store.deliver(who, async () => { });
        expect(() => store.ask(who, {
            kind: 'confirmation', question: '再来一次？', context: 'x', options: ['确认', '取消'],
        })).toThrow('question_pending');
    });
    it('still allows a fresh review to replace the pending one', async () => {
        store.ask(who, { kind: 'confirmation', question: '确认？', context: '预览内容', crmReview: true, options: ['确认录入', '取消'] });
        await store.deliver(who, async () => { });
        expect(() => store.ask(who, {
            kind: 'confirmation', question: '确认？', context: '新预览', crmReview: true, options: ['确认录入', '取消'],
        })).not.toThrow();
    });
});
