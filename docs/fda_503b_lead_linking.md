# FDA 503B → AI客户线索筛选

默认只预览一条，不发送邮件、不调用 AI，也不填造 AI 评分。新增筛选记录写入企微，PostgreSQL 的 FDA 表和专用 journal 保存关联；此流程不生成本地 `lead_screening_results` 评分行（该表用于已有 AI 筛选结果）。

## 配置和准备

先执行 `sql/014_fda_503b_lead_links.sql`。迁移只新增 FDA 关联列和恢复日志表。

沿用现有 webhook，配置下列环境变量（不要把值粘贴到日志或提交 Git）：

- `WECOM_CORP_ID`、`WECOM_SMARTSHEET_CORP_SECRET`
- `WECOM_LEAD_SCREENING_DOC_ID`、`WECOM_LEAD_SCREENING_SHEET_ID`
- `WECOM_FDA_503B_DOC_ID`、`WECOM_FDA_503B_SHEET_ID`
- `WECOM_LEAD_SCREENING_RESULTS_WEBHOOK_URL`、`WECOM_FDA_503B_WEBHOOK_URL`
- `WECOM_FDA_503B_AI_LEAD_LINK_FIELD_ID`：FDA「关联AI客户线索」，双向关联
- `WECOM_FDA_503B_ENTERED_AI_FIELD_ID`：FDA「是否已进入AI筛选」，复选框
- `WECOM_LEAD_SCREENING_FDA_LINK_FIELD_ID`：默认 f1e6un
- `WECOM_LEAD_SCREENING_CONTACT_SOURCE_FIELD_ID`：可选，筛选表的来源链接，URL 类型。未配置时新记录的「来源」文本保存 FDA 503B 和来源网址
- `WECOM_LEAD_SCREENING_CONTACT_NAME_FIELD_ID`、`WECOM_LEAD_SCREENING_CONTACT_PHONE_FIELD_ID`

必须允许智能表读取 API（包括可信 IP）。不能查询完整现有记录时直接停止，不能降级为盲目新增。配置的文档/表必须与 webhook 目标一致。请避免在运行期间手动修改关联；企微 webhook 没有比较并交换接口，读取后合并写入仍有很短的并发窗口。

## 逐步运行

```bash
python scripts/run_fda_503b_lead_linking.py
python scripts/run_fda_503b_lead_linking.py --facility-id 1
python scripts/run_fda_503b_lead_linking.py --facility-id 1 --apply
python scripts/run_fda_503b_lead_linking.py --limit 5
python scripts/run_fda_503b_lead_linking.py --limit 5 --apply
python scripts/run_fda_503b_lead_linking.py --all
python scripts/run_fda_503b_lead_linking.py --all --apply
```

确认单条关联和复选框正确后再扩大。limit 按 FDA id 排序选择前 N 条，包括已关联记录，可用于重复运行验证。

## 匹配与恢复

NFKC、大小写、空白与单词尾逗号/句点规范化；保留法人后缀、DBA、地点、连字符和单词边界。不做模糊匹配，不把 Inc 与 LLC 合并。多个候选、冲突关联、待同步本地同名线索均需人工处理。

每次写关联先读取最新值并取并集；一个客户可有多个设施。FDA 反向关联成功后才在本地标记完成。已有关联重新写入可恢复中途失败。

新增之前提交 create_started，取得 record_id 后提交 link_pending。若新增结果不明，立即停止整批；下次读取完整表，发现唯一同名记录可复用。仍未找到时保持阻塞，人工检查企微确认无记录后才可删除对应 journal 意图重试。不要自动重试新增 POST，也不要自动清空 journal。执行错误只打印安全类别，避免网络异常包含 webhook 密钥。

测试：`python -m unittest discover -s tests -p 'test_fda_lead_linking.py'`。

## 本次联调

2026-09-10：已保存用户提供的文档、表和关联字段配置并执行迁移。数据库 FDA 记录总数及有企微 ID 的数量均为 96。令牌获取成功；两张表的 get_records 均返回 48002。尚未执行企微写入，需解决当前应用的智能表格读取权限后继续单条测试。
