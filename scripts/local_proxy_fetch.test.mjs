import {test} from 'node:test';
import assert from 'node:assert/strict';
import {localProxyFetch} from './local_proxy_fetch.mjs';
test('local adapter rejects unsafe targets before network',async()=>{
 for(const url of ['http://example.com','https://user:pass@example.com','https://example.com:8443','https://127.0.0.1','https://10.0.0.1','https://[::1]','https://localhost'])await assert.rejects(localProxyFetch(url));
});
