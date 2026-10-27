import {test} from 'node:test';
import assert from 'node:assert/strict';
import {sanitizeUiText} from '../openclaw-handoff/channel-ui/utide-wecom-ui.mjs';
test('bold numbered company heading starts a separate paragraph',()=>{
 assert.equal(sanitizeUiText('地址未能提取**3. VerifiedRx Solutions — example.com**\n主体'), '地址未能提取\n\n**3. VerifiedRx Solutions — example.com**\n主体');
});
test('existing paragraph spacing, decimals and ordinary prose stay unchanged',()=>{
 for(const s of ['正文\n\n**3. 公司**','纯度 99.5%，数量 3.5 kg','Hello, please contact us.']) assert.equal(sanitizeUiText(s),s);
});

test('glued Markdown headings are separated and a table becomes labeled records',()=>{
 const output=sanitizeUiText('Rebecca — CHRO## 营业网点\n| 地点 | 地址 | 电话 |\n|---|---|---|\n| Gilbert | 1275 Road | (480) 626-4366 |');
 assert.match(output,/CHRO\n\n## 营业网点/);
 assert.match(output,/地点：Gilbert/);assert.match(output,/电话：\(480\)/);
 assert.ok(!output.includes('|---'));
});

test('tables without separators still show fields and code stays literal',()=>{
 const table='| 项目 | 内容 | 来源 |\n| 官网 | https://example.com | 官网 |';
 const result=sanitizeUiText(table);assert.match(result,/官网/);assert.ok(!result.includes('|'));
 const code='```text\nCHRO## heading\n'+table+'\n```';assert.equal(sanitizeUiText(code),code);
});
