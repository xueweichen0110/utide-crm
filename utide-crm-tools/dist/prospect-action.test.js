import { describe, it, expect } from 'vitest';
import { getToolPluginMetadata } from 'openclaw/plugin-sdk/tool-plugin';
import entry, { validConfirmation } from './index.js';
const FIELDS = ['action', 'operation', 'prospect_code', 'company_name', 'contacts', 'source_id', 'source_name',
    'sources', 'source_ref', 'import_batch_id', 'experiment_batch_id', 'source_names', 'date_type', 'start_date',
    'end_date', 'metrics', 'evidence_note', 'file_ref', 'file_id', 'mapping_hints', 'same_name_policy',
    'existing_policy', 'fields', 'mail_id', 'reason', 'advice',
    'q', 'status', 'limit', 'days', 'observation_days', 'confirmation_token'].sort();
describe('mail workbench prospect contract', () => {
    it('declares prospect_action with a closed field set', () => {
        const tool = getToolPluginMetadata(entry)?.tools?.find(value => value.name === 'utide_agent_command');
        const prospect = tool?.parameters?.properties?.prospect_action;
        expect(prospect).toBeTruthy();
        expect(Object.keys(prospect.properties).sort()).toEqual(FIELDS);
        expect(prospect.additionalProperties).toBe(false);
        expect(prospect.properties.action.anyOf.map((item) => item.const)).toEqual(['preview', 'confirm', 'cancel', 'list', 'link_resolve', 'experiment_report', 'source_report',
            'advice_import', 'advice_get', 'import_preview', 'import_cancel', 'import_confirm']);
        expect(prospect.properties.operation.anyOf.map((item) => item.const)).toEqual(['create', 'append_contact', 'update']);
        expect(prospect.properties.contacts.items.additionalProperties).toBe(false);
        expect(prospect.properties.sources.items.additionalProperties).toBe(false);
        expect(prospect.properties.date_type.anyOf.map((item) => item.const)).toEqual(['first_touch', 'reply', 'imported']);
    });
    it('accepts the preview token format the backend issues', () => {
        expect(validConfirmation('pp.' + 'a'.repeat(32))).toBe(true);
        expect(validConfirmation('ri.' + 'a'.repeat(32))).toBe(true);
        expect(validConfirmation('pp.masked***')).toBe(false);
    });
});
