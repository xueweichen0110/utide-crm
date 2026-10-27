import fs from 'node:fs/promises';
import path from 'node:path';
import { createHash, randomUUID } from 'node:crypto';
import { scopeKey } from './task-scope.mjs';

// Operational budgets only. This is never an identity or authorization mechanism.
const LIMITS = { search: 2, fetch: 4 };

const hash = value => createHash('sha256').update(value).digest('hex');

function normalizeQuery(value) {
  return String(value).trim().replace(/\s+/g, ' ').toLowerCase();
}

function normalizeUrl(value) {
  try {
    const url = new URL(String(value));
    if (!/^https?:$/.test(url.protocol)) return null;
    url.hash = '';
    return url.toString();
  } catch {
    return null;
  }
}

function validScope(scope) {
  return Boolean(scope) && ['actor', 'task', 'company'].every(
    field => typeof scope[field] === 'string' && scope[field].trim() && scope[field].length <= 1000);
}

async function withBudget({ directory, scope, kind, key, run }) {
  if (!validScope(scope)) return { success: false, error: 'trusted_task_scope_required' };
  if (typeof key !== 'string' || !key.trim() || key.length > 4000) return { success: false, error: 'invalid_budget_key' };
  const limit = LIMITS[kind];
  if (!limit) return { success: false, error: 'unknown_budget_kind' };
  await fs.mkdir(directory, { recursive: true, mode: 0o700 });
  const file = path.join(directory, hash(kind + '\n' + scopeKey(scope)) + '.json');
  const lock = file + '.lock';
  let handle;
  try { handle = await fs.open(lock, 'wx', 0o600); }
  catch (error) {
    if (error.code === 'EEXIST') return { success: false, error: 'budget_busy_do_not_repeat' };
    throw error;
  }
  try {
    let state = { used: 0, entries: {} };
    try { state = JSON.parse(await fs.readFile(file, 'utf8')); }
    catch (error) { if (error.code !== 'ENOENT') throw new Error('budget_state_unreadable'); }
    if (!Number.isInteger(state.used) || state.used < 0 || !state.entries || typeof state.entries !== 'object') {
      throw new Error('budget_state_unreadable');
    }
    if (Object.hasOwn(state.entries, key)) return { ...state.entries[key], reused: true, used: state.used, limit };
    if (state.used >= limit) {
      return { success: false, error: `${kind}_budget_exhausted`, used: state.used, limit, hint: 'do_not_change_task_or_company_to_reset' };
    }
    async function save() {
      const temp = file + '.' + randomUUID() + '.tmp';
      await fs.writeFile(temp, JSON.stringify(state), { mode: 0o600, flag: 'wx' });
      await fs.rename(temp, file);
    }
    state.used++;
    state.entries[key] = { success: false, error: 'previous_attempt_incomplete_do_not_repeat' };
    await save(); // Persist before networking, including crashes and failed attempts.
    let result;
    try { result = await run(state.used); }
    catch (error) {
      // Never echo upstream payloads, keys or network errors; a failure still consumes budget.
      const category = error && ['timeout', 'search_failed', 'fetch_failed'].includes(error.code) ? error.code : `${kind}_failed_do_not_repeat`;
      result = { success: false, error: category };
    }
    state.entries[key] = result;
    await save();
    return { ...result, reused: false, used: state.used, limit };
  } finally {
    await handle.close();
    await fs.unlink(lock);
  }
}

export async function budgetedSearch({ directory, scope, query, run, cacheVersion = 'overseas-v2' }) {
  const normalized = normalizeQuery(query);
  const key = `${cacheVersion}\n${normalized}`;
  if (!normalized) return { success: false, error: 'invalid_query' };
  return withBudget({ directory, scope, kind: 'search', key, run: attempt => run(query, attempt) });
}

export async function budgetedFetch({ directory, scope, url, run, cacheVersion = 'page-fetch-v1' }) {
  const normalized = normalizeUrl(url);
  if (!normalized) return { success: false, error: 'invalid_url' };
  return withBudget({ directory, scope, kind: 'fetch', key: `${cacheVersion}\n${normalized}`, run: () => run(normalized) });
}

export const BUDGET_LIMITS = LIMITS;
