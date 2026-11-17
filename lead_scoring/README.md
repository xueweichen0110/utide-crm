# lead_scoring

独立的线索打分模块：模型只负责给出**可审计的分项判断**，总分与层级由代码计算。
不依赖数据库、不依赖本仓库其他代码，复制这个文件夹即可在别的项目里用。

- 提示词版本：`V4`（`config.PROMPT_VERSION`）
- 规则版本：`lead-scoring-rule-v1`（`config.RULE_VERSION`）

## 为什么单独拆出来

原来的 V3 把评分权交给了模型：提示词只规定"七项各占多少分"，模型自己相加后填总分，
层级也由模型判定，代码只校验范围。结果是同一份证据重跑可能得到不同层级，而且没人能
指着一行代码说明"为什么是 A"。

V4 把边界收回来：

| | V3 | V4 |
|---|---|---|
| 分项分 | 模型在心里算，不输出 | 模型输出 7 个有上限的维度分 |
| 总分 | 模型自加 | 代码求和 |
| 层级 | 模型判定 | 代码按阈值 + 否决规则判定 |
| 模型自评层级 | 直接生效 | 只入库审计，不生效 |
| 采样温度 | 供应商默认 | 固定 0 |

## 快速开始

### 后端模型选择（2026-11-07）

需求：沿用 `LEAD_SCREENING_MODEL` 选择服务，`get_client()` 的调用方式不变。
技术方案：统一在 `engine.get_client()` 读取环境配置；模型名称以 `deepseek` 开头
（判断时忽略大小写和首尾空格）使用 `DEEPSEEK_API_KEY`、`DEEPSEEK_BASE_URL`，
其余名称沿用 `KIMI_API_KEY`、`KIMI_BASE_URL`。实际发送的模型 ID 仍由原调用方提供。
模型名称及所选服务的 Key、地址均须配置；错误提示点名缺失变量，不能改用另一家的凭据。
这是显式配置选择，不是失败后自动切换；不修改提示词、评分或邮件保存规则。

验收：两家服务选择正确；未选择的服务可以不配置；缺模型/Key/地址时阻止创建客户端；
既有评分与邮件生成回归通过。测试使用假凭据，不调用实际模型。
本地验证结果与服务器同步状态见本文末尾。服务器须同步实际使用的函数并更新容器环境，
本地改动不代表运行中的服务器已生效。不要上传整个独立模块去覆盖尚未核对的线上版本。

### 1. 作为库调用（推荐给其他 agent）

把整个 `lead_scoring/` 目录放到目标项目的根目录，然后：

```python
from lead_scoring import grade_judgement, score_evidence

# 已经拿到模型输出（或要重算历史记录）：纯规则，不联网
record = grade_judgement(judgement_dict)
record["ai_lead_tier"]        # S / A / B / C / Exclude
record["ai_priority_score"]   # 0-100
record["grade_reasons"]       # 命中的否决/封顶规则

# 只有证据：调模型打分再定级
record = score_evidence({"company_name": "Acme Labs", "...": "..."})
```

### 2. 作为命令调用

在本仓库根目录（`lead_scoring` 的父目录）执行：

```bash
# 只有证据 → 调模型 → 定级
python -m lead_scoring --input evidence.json --pretty

# 已有模型输出 → 纯规则定级，不联网
python -m lead_scoring --judgement judgement.json --pretty

# 只看规则本身（维度、阈值、规则版本）
python -m lead_scoring --rubric
```

stdout 只输出一个 JSON 对象，诊断信息走 stderr，便于被另一个程序直接消费。
`--out result.json` 可同时落盘。

### 3. 跑示例

```bash
python lead_scoring/examples/score_from_another_agent.py
```

## 规则契约

### 维度（合计 100 分）

| key | 满分 | 含义 |
|---|---:|---|
| `demand_evidence` | 25 | 明确采购或需求证据 |
| `product_fit` | 20 | 产品与应用匹配 |
| `closed_customer_similarity` | 15 | 与成交客户画像相似度 |
| `high_value_similarity` | 10 | 高价值客户相似度 |
| `expected_value` | 10 | 预期商业价值 |
| `repeat_channel` | 10 | 复购或渠道潜力 |
| `contactability` | 10 | 可触达性 |

提示词内附带了每一档的锚点描述（例如 `demand_evidence` 0 分表示完全无采购迹象，
20-25 分表示有 RFQ、中标或明确批量采购），避免模型凭感觉给分。

### 层级阈值

| 层级 | 总分 |
|---|---:|
| S | ≥ 85 |
| A | ≥ 70 |
| B | ≥ 50 |
| C | ≥ 30 |
| Exclude | < 30 |

**这组阈值尚未用历史成交/流失线索校准**，属于可配置的业务决策，不是测量值。
改阈值时请同时升 `RULE_VERSION`。

### 否决规则（直接 Exclude）

1. `is_competitor_or_manufacturer = Yes` 且 `ai_external_sourcing = Weak`
   → 竞品或自产，无外购迹象。
2. `ai_commercial_fit = Weak` 且 `ai_external_sourcing = Weak` 且总分 < 55。
3. `demand_evidence = 0` 且 `product_fit = 0`。

### 封顶规则（只降不升）

- `ai_confidence = Low` → 层级封顶 C。
- 任一维度缺失 → 层级封顶 C。

### 复核标记（只改状态，不改层级）

- 命中任何否决或封顶；
- 存在非法枚举值；
- `demand_evidence ≤ 3` 的高分线索；
- S 级但 `contactability ≤ 3`（联系不上，需人工补联系方式）。

### 执行顺序

`基础层级 → 否决 → 封顶 → 复核标记`。封顶永不提升层级，否决优先于封顶。

## 输出字段

`grade_judgement` / `score_evidence` 返回一个扁平 dict，除 V3 已有的商业判断字段外，新增：

| 字段 | 说明 |
|---|---|
| `dimension_scores` | 7 个维度分 |
| `ai_priority_score` | 代码求和所得总分（0-100） |
| `ai_lead_tier` | 代码判定层级 |
| `ai_suggested_tier` | 模型自评层级，**仅审计** |
| `ai_value_potential_score` | 由价值档位推导，非模型给数 |
| `ai_screening_status` | `scored` / `needs_review` |
| `grade_reasons` | 命中的规则代码（见 `rubric.REASON_LABELS`） |
| `missing_dimensions` | 缺失的维度 key |
| `validation_warnings` | 非法枚举等告警 |
| `scoring_rule_version` / `prompt_version` | 复现依据 |

邮件草稿只有在最终层级为 S/A/B 时才保留，其余层级由代码清空。

## 版本管理

- 改**权重、阈值、否决规则**：升 `config.RULE_VERSION`。
- 改**提示词文本**：升 `config.PROMPT_VERSION`。
- 两个版本号都会写进结果记录，用于事后复现，不能只升代码不升版本。

`PROMPT_VERSION` 故意不做环境变量覆盖：本模块只带一份提示词，环境覆盖只会让入库版本与实际
用的提示词不一致。回滚提示词请回滚代码。

## 与主系统的关系

本仓库的 `app/screening/lead_screening_runner.py` 与
`app/screening/candidate_screening_runner.py` 都从这里导入提示词、模型调用和定级函数，
不再各自维护一份。展会/名录类流程使用 `prompt.DIRECTORY_PROMPT`（不含评分 schema）。

## 目录结构

```
lead_scoring/
├── __init__.py          对外 API
├── __main__.py          python -m lead_scoring
├── config.py            维度、阈值、价值映射、枚举白名单、版本号
├── rubric.py            纯规则：归一化、求和、定级、否决、封顶
├── prompt.py            V4 提示词与用户提示词构造
├── engine.py            模型调用 + 定级编排
├── products.py          产品名清洗
├── examples/            可直接运行的示例
└── tests/               单元测试（无网络、无数据库）
```

## 测试

```bash
# 仓库根目录
python -m unittest discover -s lead_scoring/tests -t .

# 或进入 lead_scoring 目录
python -m unittest discover -s tests
```

覆盖：阈值边界、否决、封顶、缺失维度、非法枚举、幂等性、价值分推导、产品名清洗、
提示词不含总分字段。

## 依赖

纯规则路径零依赖（标准库即可）。
`score_evidence` / `python -m lead_scoring --input` 需要：

```
openai>=1.0
```

以及环境变量 `LEAD_SCREENING_MODEL` 与所选服务的配置：

- `deepseek` 开头：`DEEPSEEK_API_KEY`、`DEEPSEEK_BASE_URL`。
- 其余模型：`KIMI_API_KEY`、`KIMI_BASE_URL`。

所选服务的地址现在必须显式配置，不能沿用旧的“地址可选”说明。
不修改真实 `.env` 或复制密钥；容器须实际收到所选配置才可调用。

## 本次验证与部署状态（2026-11-07）

`python -m unittest tests.test_lead_scoring_package tests.test_mail_generation_usage tests.test_mail_batch -v`
共 65 项离线测试通过，包含 6 项客户端选择测试。
未连接真实模型、邮箱或数据库。用户已回传服务器旧函数、镜像和源码改动情况；
正式准备步骤见 [模型同步说明](../docs/mail-model-provider-switch.md)。尚未更新服务器。
