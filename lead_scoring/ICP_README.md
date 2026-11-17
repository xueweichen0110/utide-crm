# 当前ICP评分入口

联系人补全：`public_contacts.py`负责公开字段提取、逐项引文/值校验、个人与公司渠道分离；`contact_routes.json`维护503A、503B及其他角色的渠道顺序和预算。优先S/A/B1且无未解除复核任务；姓名岗位缺失留空，不生成邮箱或LinkedIn slug，不声称可投递。通过IQS定位FDA/州执照/NPPES等公开页面，未接入Apollo/Hunter或直接FDA/NPPES API。本次本地接续入口为outputs/DCAT_ImportYeti_汇总评分_20261116/contact_background.py，等待公司评分完成后运行，原评分任务不重启；另导出含联系人版并保留原评分表。

渠道型S试用版本`icp-shadow-20261116-r2-channel-s`：保留明确需求S，新增`peptide_raw_material`、`channel_operations`、`downstream_coverage`三项均有可校验原文且确认符合的渠道价值路径。三项不代替当前采购需求，任一未知不自动判C。`quality_risk`独立核验历史事件和整改情况，不改变ICP等级；`qualification_path`保留触发路径。历史字段快照缺新字段不会自动升S。实际效果以两家名称起跑的IQS测试为准，不以聊天检索结果替代。

2026-11-16字段细化：`icp_context_rules.json`中的`field_definitions`是共用字段字典，由核心提取及上下文分类提示词共同引用。新增主体关系、多业务角色、组织规模三类，已有8类补充事实归属、能力层级及项目时间边界。核心JSON结构、等级映射和角色先验不变，尚未重新提取全批字段。

`review_tasks`区分`evidence_repair`（原文核验）、`entity_verification`（主体核实）、`business_arbitration`（项目/采购路径冲突或规则外信号）。旧`needs_arbitration`保留为兼容总标记，不能直接统计为人工业务仲裁量。引文通过只证明原文存在，不证明语义判断成立。

这是新ICP试用模块，独立于仍被现有业务调用的V4公共API。迁移代码不代表批准覆盖生产CRM或自动发信。

|文件|职责|
|---|---|
|icp.py|字段提取提示词、原文引用校验、确定性分级|
|icp_rules.json|硬条件到S/A/B1/B2/B3/C的映射及角色先验|
|icp_context.py|常规上下文字段、仲裁、B3复核标记|
|icp_context_rules.json|常规/仲裁类别；独立分类版本|
|evidence_flow.py|有预算上限的首次自动补证控制器|
|evidence_store.py|原文归档、字段证据关联、增量切片研究|
|research_runtime.py|DeepSeek/IQS适配；不再导入旧评分实验或外部实验脚本|

```python
from lead_scoring.icp import grade
from lead_scoring.icp_context import evaluate

decision = grade(raw_fields, documents)
with_context = evaluate(raw_fields, documents, classified_signals)
```

当前批次运行入口仍为scripts/run_v27_random20.py；已有信号重归类为scripts/rescore_v27_context.py。它们已导入本目录当前实现。旧核心、历史实验及一次性迁移记录共28份已移入archive/icp-experiments-20261114，原证据及评分结果不删除。仍在服务其他检索/主体研究工具的历史辅助脚本未强移，以免断链。

迁移验证：原20家r2快照重算，除新增两条版本元数据外，所有结果与迁移前一致；归档28份哈希校验通过；51项离线测试通过。没有新增模型调用、修改表格评级、重启服务或提交代码。

环境优先使用进程变量或UTIDE_RESEARCH_ENV指定的.env；为兼容当前机器，暂支持既有WorkBuddy配置文件位置和本项目.env。不会打印密钥；不再导入WorkBuddy的评分脚本。DeepSeek配置DEEPSEEK_API_KEY、DEEPSEEK_BASE_URL；IQS配置IQS_API_KEY、IQS_ENDPOINT。保留KIMI变量作为当前机器兼容项，优先DeepSeek变量。运行前应按实际账户明确配置，不把兼容变量当模型能力说明。

## 哪些变化影响等级

- 常规上下文分类新增、核心事实和判定表不变：核心等级不变，仲裁或下一步可变。
- 原文补证改变identity/industry/business_model/role/demand/procurement_adverse等判级输入：允许等级变化，须保存证据。
- 硬门槛、等级映射、需求定义或先验强弱改变：可能改变等级，须更新分级版本并回放验证。
- 模型重新提取也可能给出不同字段；确定性仅保证同一字段快照＋同一规则版本同级。

decision同时记录grading_rule_version和context_rule_version，兼容保留rule_version。新增分类也必须以证据为前提，不能用分组消除真正冲突。

测试：python -m unittest discover -s lead_scoring/tests -t . 。全部离线，无API费用。当前仍是试用版，高B2、证据语义及少量仲裁未解决；未宣称整体准确率。
