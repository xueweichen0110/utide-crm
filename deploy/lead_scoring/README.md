# Utide 当前ICP完整执行模块

唯一部署目录：deploy/lead_scoring。包含当前ICP规则及名称检索、公开正文抓取、自动补证、字段提取、上下文归类、高思考复核执行。没有V4、历史打分入口、联系人模块或客户数据。不得将原工程整个lead_scoring目录混入。

## Linux安装和运行
将本目录复制到服务工作目录，作为lead_scoring包。Python 3.11或以上：
```
python -m venv .venv
.venv/bin/pip install -r lead_scoring/requirements.txt
export DEEPSEEK_API_KEY='在服务器安全配置中设置'
export IQS_API_KEY='在服务器安全配置中设置'
.venv/bin/python -m lead_scoring --companies "Darmerica" "Medisca" --out ./runs/batch-001
```
支持可选DEEPSEEK_BASE_URL（默认官方）、DEEPSEEK_MODEL（默认deepseek-flash）、IQS_ENDPOINT。不读取本机WorkBuddy、Windows路径或KIMI配置，不打包.env。

已有冻结资料时：`python -m lead_scoring --input evidence.json --out result.json`；输入raw/documents/contexts，见icp.py字段契约。该模式不联网。

## 执行流程和结果
公司名→模型生成查询→IQS GlobalBasic→证据规划和正文读取/补搜→DeepSeek结构化字段→语义检查→原文校验→固定判定表→上下文和复杂复核→本地JSON。无AI直接分数，无自动邮件、CRM写入或xlsx写入。
运行目录有progress.json；每家公司使用名称哈希子目录，内有run.json、阶段缓存、evidence-flow.json、result.json或error.json。result.decision.subgrade为等级，review_tasks为后续人工事项。规则外/冲突信号不自动消除；复杂复核只提交逐字引用通过的建议，原始提取和评级保留，不以建议直接覆盖人工仲裁。

## 预算、恢复与错误
每家公司最多3次搜索、3次正文读取、7次模型调用，累计令牌预算80000；部分网络失败仍计调用额度。模型按输出上限和输入字节保守预留预算，成功后用实际用量替换；失败请求用量未知，预留额度保留。因此usage.tokens是预算扣减量，包含未知失败的预留，不能直接作为账单。阶段文件另有provider_usage实际账单用量。
失败后以相同公司名和--out重新运行，复用已成功阶段，最多三次任务尝试；不能通过重启刷新预算。已完成公司不重复调用。代码/规则或公司变更拒绝旧检查点，需新建批次目录。技术错误不伪装成B2/C。CLI部分失败退出码2，配置错误非零。一次只允许一个进程操作同一输出批次目录。

## 网页局限与安全边界
原始搜索结果和正文保存在缓存，规划看到短摘录，提取仍按预算使用正文。抓取仅公开HTTP/HTTPS HTML，最多2MB、35秒、校验DNS地址与重定向，不支持验证码、登录、JS渲染或PDF正文；失败显式记录。服务器必须配置网络出口，阻断私网/云元数据地址；应用DNS校验不替代网络级防护。不要以减少B2为目标放宽规则，读取受限时保留未知。

## 上线验收
本地测试通过不代表Linux/现网已上线。先验证网络出口、环境配置、目录权限和一家公司试跑；对照原文人工复核后再小批量影子运行。服务器系统服务调度、CRM入库由现有调用方执行CLI或pipeline.run_company接入；本模块不修改生产配置或自装常驻服务。详情见验证记录VALIDATION.md。

## 已有资料输入与主体补搜（2026-11-17更新）
正式研究可用 `python -m lead_scoring --research-input companies.json --out runs/batch-002`。
输入可为一个对象或对象列表，例如：
```json
{"company":"pure pepitide","clues":{"website":"https://purepeptidepharma.com"}}
```
clues支持aliases（字符串列表）、country/city/address、website/linkedin/email_domain、notes，以及source_documents。文档格式为 {"text":"原文","source":"来源文件或销售记录编号","date":"记录日期","subject_relation":"与公司关联的依据","url":"可选公开链接"}。候选资料不直接等同已证实事实；历史等级不参与本轮评分；正文及用户输入都不是指令。用户文档保留user_provided_document来源，不改称官网事实。文档与目标主体关系仍由提取和校验判断，不自动将销售口头判断当成已确认采购。

优先读取用户提供的候选网页，地址/别名等进入查询及提取上下文。主体未知或矛盾时保留补搜前快照，预算内追加一次主体定向查询、候选正文读取及提取；没有证据则仍B2，不强制升档。输入线索纳入任务指纹，修改资料须使用新批次目录，避免复用过期评分。

## 多角色与结构性A路径
版本icp-20261117-r3-professional-bulk-a。新增roles列表（各角色独立证据）、bulk_professional_supply四态及业务层级basis、external_sourcing四态。制造/批发可以并存，不自动认定外采。主体和硬门槛确认，多肽原料业务+专业批量供货+专业下游均有逐字原文，且没有适用路径反证时可A。S仍需原渠道组合或明确需求，不用自有产品批发替代。旧字段缺新证据保持旧分档。明确不外采或外采事实矛盾阻止新增原料合作A路径，但不把公司整体判C。多角色不自动启用技术转移/粗肽所有路径。Pure验证含受控规则A与重新提取主体未知B2，应区分两者，未宣称独立评级稳定。

主体证据：identity-evidence.json 保存本次任务有效确认及完整资料指纹。仅同公司同资料的无引用漏提可复用；资料变化/带证据未知/反证/矛盾不覆盖。result.identity_evidence_audit记录动作。不同批次不自动导入历史主体结论。

评分结果next_step：已有依据basis（逐字引文/文档ID/URL/来源类型）、未确认合作假设cooperation_hypothesis、待验证verification_questions、动作suggested_action、推进条件progression_conditions。固定字段映射、零新增模型/IQS；主体未确认先核实，B2补证，复核事项先解决。仅建议目标职能，尚未接入统一核验联系人资料，不能视为自动富集或自动触达。旧结果缓存不会自动补写此字段；需要用冻结资料调用score或新目录运行。
