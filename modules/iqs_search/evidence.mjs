// Relevant-evidence extraction for IQS results.
// Purpose: keep contact/business facts that appear late in long page text instead of
// silently dropping everything after a fixed character budget. Every snippet keeps its
// own source URL; results are never merged across companies by this module.

const MAX_TEXT = 200000;
const MAX_SNIPPET = 180;
const MAX_CONTACTS_PER_RESULT = 4;
const MAX_FACTS_PER_RESULT = 3;
const MAX_EMAILS = 6;
const MAX_PHONES = 4;
const MAX_PERSONS = 3;
const MAX_TOTAL_CONTACTS = 12;
const MAX_TOTAL_FACTS = 10;
const MAX_TOTAL_EVIDENCE_CHARS = 6000;

const EMAIL_RE = /[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+/g;
const PHONE_RE = /(?:(?:\+|00)\d{1,3}[\s.\-]?)?(?:\(?\d{2,4}\)?[\s.\-]?){2,5}\d{2,4}/g;
const PERSON_HINT_RE = /(CEO|CTO|COO|CFO|CMO|President|Vice President|VP\b|Director|Manager|Head of|Founder|Co-?founder|Owner|Sales|Marketing|Procurement|Purchasing|Business Development|Technical|Engineer|Chemist|销售|市场|采购|技术|工程|经理|总监|负责人|总经理|董事长|创始人|主管)/i;
const PERSON_HINT_GRE = new RegExp(PERSON_HINT_RE.source, 'gi');
const BUSINESS_HINT_RE = /(peptide|peptides|\bAPI\b|CDMO|CMO|GMP|manufactur|supplier|distribut|biotech|pharmaceut|cosmetic|nutraceut|logistics|software|technology|consulting|retail|financial|specializ|headquarter|founded|our (?:products|services)|原料|多肽|肽|生产|供应|出口|厂家|研发|定制|合成|代理|软件|物流|零售|主营|成立于|专注于)/i;
const NOISE_EMAIL_RE = /(example\.(com|org|net)|domain\.(com|net)|email\.com|sentry|wixpress|godaddy|squarespace|cloudflare|@2x|@3x)/i;
const NAME_RE = /\b([A-Z][a-z]{1,20}(?: [A-Z][a-z]{1,20}){1,2})\b/;
const SENTENCE_SPLIT_RE = /[。！？!?；;\n]|(?<=\.)\s+(?=[A-Z])/;

function normalize(text) {
  return String(text || '').replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ').trim();
}

function window(text, index, radius = MAX_SNIPPET) {
  const start = Math.max(0, index - radius);
  const end = Math.min(text.length, index + radius);
  return { snippet: text.slice(start, end), offset: start, truncated: start > 0 || end < text.length };
}

function digitsOf(value) {
  return (value.match(/\d/g) || []).length;
}

function plausiblePhone(value) {
  const digits = digitsOf(value);
  return digits >= 7 && digits <= 20;
}

// Never invent a contact: every candidate must come from provider text.
function contactCandidates(text, limit) {
  const out = [];
  const seen = new Set();
  const push = (kind, value, index) => {
    const clean = kind === 'email' ? value.toLowerCase() : value.replace(/\s+/g, ' ').trim();
    if (!clean || seen.has(kind + clean) || out.length >= limit) return;
    seen.add(kind + clean);
    out.push({ kind, value: clean, ...window(text, index) });
  };
  // A long unbroken non-email string caused quadratic regex backtracking.
  // Restrict matching to bounded windows around actual @ signs; retain source offsets.
  const emailMatches=[];
  for (let at=text.indexOf('@');at>=0;at=text.indexOf('@',at+1)) {
    const start=Math.max(0,at-64),end=Math.min(text.length,at+255);
    for(const match of text.slice(start,end).matchAll(EMAIL_RE)) {
      const index=start+match.index;
      if(index>0 && /[A-Za-z0-9._%+-]/.test(text[index-1]))continue;
      const after=index+match[0].length;
      if(after<text.length && (/[A-Za-z0-9-]/.test(text[after])
          || text[after]==='.' && /[A-Za-z0-9]/.test(text[after+1]||'')))continue;
      emailMatches.push({0:match[0],index});
    }
  }
  for (const match of emailMatches) {
    if (NOISE_EMAIL_RE.test(match[0])) continue;
    push('email', match[0], match.index);
  }
  for (const match of text.matchAll(PHONE_RE)) {
    if (!plausiblePhone(match[0])) continue;
    push('phone', match[0], match.index);
  }
  return out;
}

function personCandidates(text, limit) {
  const out = [];
  const seen = new Set();
  PERSON_HINT_GRE.lastIndex = 0;
  for (const match of text.matchAll(PERSON_HINT_GRE)) {
    if (out.length >= limit) break;
    const around = text.slice(Math.max(0, match.index - 80), match.index + 120);
    const name = around.match(NAME_RE);
    const role = match[0];
    const key = (name ? name[1] : '') + role;
    if (seen.has(key)) continue;
    seen.add(key);
    const point = text.indexOf(role, Math.max(0, match.index));
    out.push({
      kind: 'person',
      value: name ? `${name[1]}（${role}）` : role,
      guessed_name: !name,
      ...window(text, point < 0 ? match.index : point),
    });
  }
  return out;
}

function businessFacts(text, limit) {
  const out = [];
  const seen = new Set();
  let consumed = 0;
  for (const sentence of text.split(SENTENCE_SPLIT_RE)) {
    if (out.length >= limit || consumed > MAX_TEXT) break;
    const trimmed = sentence.trim();
    if(/cookie policy|privacy policy|terms of use|all rights reserved/i.test(trimmed))continue;
    if (trimmed.length < 12 || !BUSINESS_HINT_RE.test(trimmed)) continue;
    const matched = [...new Set((trimmed.match(BUSINESS_HINT_RE) || []).map(x => x.toLowerCase()))].slice(0, 4);
    const key = trimmed.slice(0, 60).toLowerCase();
    if (seen.has(key)) continue;
    seen.add(key);
    consumed += trimmed.length;
    out.push({
      kind: 'business',
      snippet: trimmed.length > MAX_SNIPPET * 2 ? trimmed.slice(0, MAX_SNIPPET * 2) : trimmed,
      truncated: trimmed.length > MAX_SNIPPET * 2,
      matched,
    });
  }
  return out;
}

export function extractEvidence({ title = '', url = '', mainText = '' } = {}) {
  const text = normalize(mainText).slice(0, MAX_TEXT);
  const contacts = [
    ...contactCandidates(text, MAX_EMAILS + MAX_PHONES),
    ...personCandidates(text, MAX_PERSONS),
  ].slice(0, MAX_CONTACTS_PER_RESULT);
  const facts = businessFacts(text, MAX_FACTS_PER_RESULT);
  const hasDirectContact = contacts.some(c => c.kind === 'email' || c.kind === 'phone');
  return {
    url,
    title: String(title).slice(0, 200),
    text_scanned: text.length,
    text_truncated: normalize(mainText).length > MAX_TEXT,
    contacts: contacts.map(c => ({ ...c, source: url })),
    facts: facts.map(f => ({ ...f, source: url })),
    evidence_status: hasDirectContact ? 'contact_found' : (contacts.length || facts.length ? 'partial' : 'none'),
  };
}

// Bounded, source-preserving merge for ONE company. Callers must pass one company only;
// this module never merges evidence across different companies.
export function mergeEvidence(items, company = '') {
  let contacts = [];
  const facts = [];
  const seenContact = new Set();
  const seenFact = new Set();
  let chars = 0;
  for (const item of items || []) {
    for (const contact of item.contacts || []) {
      const key = contact.kind + contact.value;
      if (seenContact.has(key) || contacts.length >= MAX_TOTAL_CONTACTS) continue;
      const size = contact.snippet.length;
      if (chars + size > MAX_TOTAL_EVIDENCE_CHARS) continue;
      seenContact.add(key);
      chars += size;
      contacts.push(contact);
    }
    for (const fact of item.facts || []) {
      const key = fact.snippet.slice(0, 60).toLowerCase();
      if (seenFact.has(key) || facts.length >= MAX_TOTAL_FACTS) continue;
      const size = fact.snippet.length;
      if (chars + size > MAX_TOTAL_EVIDENCE_CHARS) continue;
      seenFact.add(key);
      chars += size;
      facts.push(fact);
    }
  }
  const emails = contacts.filter(c => c.kind === 'email').map(c => c.value);
  const phones = contacts.filter(c => c.kind === 'phone').map(c => c.value);
  const people = contacts.filter(c => c.kind === 'person').map(c => c.value);
  const status = emails.length || phones.length ? 'contact_found'
    : (people.length || facts.length ? 'partial' : 'none');
  return {
    company,
    contacts,
    facts,
    sources: [...new Set((items || []).map(i => i.url).filter(Boolean))].slice(0, 8),
    verified: {
      emails: [...new Set(emails)],
      phones: [...new Set(phones)],
      people: [...new Set(people)],
    },
    missing: [
      ...(emails.length ? [] : ['email']),
      ...(phones.length ? [] : ['phone']),
    ],
    evidence_status: status,
    verification: 'public_source_extract_not_deliverability_verified',
    note: '证据片段来自公开检索结果并保留各自来源；未出现的内容不得推测或补全。',
  };
}
