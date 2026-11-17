import { describe, it, expect } from 'vitest';
import { prettyPreview } from '../src/index.js';
describe('CRM preview rendering', () => {
    it('renders a single customer as readable lines, not JSON', () => {
        const out = prettyPreview({ customer: { customer_name: '验收测试2', status: '新线索', country_region: 'US' } });
        expect(out).toBe('客户名称：验收测试2\n状态：新线索\n国家/地区：US');
        expect(out).not.toContain('{');
        expect(out).not.toContain('customer_name');
    });
    it('drops empty optional fields', () => {
        const out = prettyPreview({ customer: { customer_name: 'Acme', status: '新线索', source: null, country_region: '  ' } });
        expect(out).toBe('客户名称：Acme\n状态：新线索');
    });
    it('titles each object when several are written together', () => {
        const out = prettyPreview({
            customer: { customer_name: 'Acme', status: '新线索' },
            contact: { contact_name: 'John', email: 'john@acme.com' },
        });
        expect(out).toContain('【客户】\n客户名称：Acme');
        expect(out).toContain('【联系人】\n姓名：John\n邮箱：john@acme.com');
    });
    it('flags similar names for human review', () => {
        const out = prettyPreview({
            customer: { customer_name: 'Acme Peptides' },
            similar_customers: { state: 'ok', items: [{ company_name: 'Acme Peptide Inc' }, { company_name: 'ACME' }] },
        });
        expect(out).toContain('疑似同名：Acme Peptide Inc、ACME（请核对是否同一家）');
    });
    it('admits when the duplicate check could not run', () => {
        const out = prettyPreview({ customer: { customer_name: 'Acme' }, similar_customers: { state: 'unavailable', items: [] } });
        expect(out).toContain('查重：本次未能自动完成');
    });
    it('truncates long free text so one field cannot flood the message', () => {
        const out = prettyPreview({ activity: { raw_text: 'x'.repeat(200) } });
        expect(out.endsWith('…')).toBe(true);
        expect(out.length).toBeLessThanOrEqual('内容：'.length + 121);
    });
    it('returns an empty string for an unusable payload', () => {
        expect(prettyPreview(null)).toBe('');
        expect(prettyPreview({})).toBe('');
    });
});
