// Task-owned budget. Callers must keep one instance per authorized task/company.
export function createResearchBudget() {
  const seen = {search:new Set(), fetch:new Set()};
  const limits = {search:2, fetch:4};
  return {
    take(kind, key) {
      if (!Object.hasOwn(limits, kind) || typeof key !== 'string' || !key.trim()) return false;
      key = key.trim();
      if (seen[kind].has(key) || seen[kind].size >= limits[kind]) return false;
      seen[kind].add(key); // Failed attempts still consume the budget.
      return true;
    },
    counts() { return {search:seen.search.size, fetch:seen.fetch.size}; },
  };
}

// Explicitly allowlisted, bounded handoff; never forward raw provider payloads.
const SUMMARY_LIMITS = {company:200, customer_type:100, business:1200, contact:200, email:320, phone:100, evidence_status:300, missing:400};

export function researchSummary(value = {}) {
  const result = {};
  for (const [field, limit] of Object.entries(SUMMARY_LIMITS)) {
    if (typeof value[field] === 'string') result[field] = value[field].slice(0, limit);
  }
  result.sources = Array.isArray(value.sources) ? value.sources.filter(x =>
    typeof x === 'string' && /^https?:\/\//i.test(x)).slice(0,4).map(x=>x.slice(0,1000)) : [];
  return result;
}

// Handoff to the writing stage: verified facts, sources and gaps only. Raw pages, search
// JSON and intermediate process text must never reach the mail generation context.
export function writingHandoff(value = {}) {
  const summary = researchSummary(value);
  return {...summary, contact_sources: Array.isArray(value.contact_sources)
    ? value.contact_sources.filter(x => typeof x === 'string' && /^https?:\/\//i.test(x)).slice(0,4).map(x=>x.slice(0,1000)) : [],
    research_text_removed: true};
}

export const WRITING_ALLOWED_FIELDS = [...Object.keys(SUMMARY_LIMITS), 'sources', 'contact_sources', 'research_text_removed'];

export function assertNoRawResearch(value) {
  const forbidden = ['raw','page_text','html','mainText','markdownText','snippets','pageItems','web'];
  const found = forbidden.filter(field => field in (value || {}));
  if (found.length) throw new Error(`研究原文字段不得进入写信上下文：${found.join(',')}`);
  return true;
}
