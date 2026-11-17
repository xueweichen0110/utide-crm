# AI 线索打分契约（V4）

更新日期：2026-11-07
适用对象：本仓库线索筛选链路，以及任何要复用同一套打分口径的其他 agent 会话
模块位置：`lead_scoring/`（独立包，可整体复制到其他项目）
提示词版本：`V4`　规则版本：`lead-scoring-rule-v1`

## 1. 任务与范围

把"模型给分给层级"改成"模型给分项判断，代码算总分和层级"，并把打分能力从主链路里
拆成可复用模块，供另一个 agent 会话直接调用。

范围内：
- 7 维度分项打分、代码求和、代码定级、否决与封顶规则；
- 固定采样温度，消除同证据不同结果；
- 分项分、模型自评层级、规则版本的落库设计；
- 独立包 `lead_scoring/` 及其 CLI、示例、测试。

范围外：
- 阈值的历史校准（缺基准集，见第 8 节）；
- 企微字段结构变更（现有字段够用，未新增表格列）；
- 展会/名录流程的 schema 改造（只换成复用 `DIRECTORY_PROMPT`）。

## 2. 依据

| 类型 | 文件 | 说明 |
|---|---|---|
| 现状代码 | `app/screening/lead_screening_runner.py`（改前 V3） | 线上唯一打分入口 |
| 现状代码 | `app/screening/candidate_screening_runner.py` | 候选池复用同一提示词与校验 |
| 现状代码 | `app/agent/exhibitors.py` | 展会流程截取提示词前段 |
| 差异记录 | `docs/lead-screening-prompt-v3-20261107.md` | V3 提示词全文与三套实现对照 |
| 流程约定 | `AGENTS.md`、`docs/development-alignment.md` | 开发前核对与交付要求 |
| 迁移草案 | `sql/030_lead_scoring_dimensions.draft.sql` | 尚未在任何库执行 |

缺口：本条链路没有独立 PRD；打分口径来自提示词正文与业务口述（成交客户画像、订单价值档位）。
本次把口径固化为 `lead_scoring/README.md` 的规则表，作为技术设计基线。

## 3. 需求与实现对照

| 需求 / 验收项 | 设计方案 | 当前实现 | 验证方式 |
|---|---|---|---|
| 同一份证据必须得到同一层级 | 模型只输出维度分，代码求和定级；温度固定 0 | 已实现（`rubric.decide_grade`、`engine.DEFAULT_TEMPERATURE=0`） | `tests/test_scoring.py::test_grading_is_deterministic` |
| 层级可解释 | 存储 7 维度分 + 命中规则代码 + 每维一句理由 | 已实现（`grade_reasons`、`dimension_rationale`） | 单测断言规则命中；CLI 输出可见 |
| 改阈值可复现历史 | 结果记录 `scoring_rule_version` | 已实现，规则版本硬编码不可被环境覆盖 | `grade_judgement` 返回字段 |
| 模型判断不直接决定层级 | `ai_suggested_tier` 仅入库 | 已实现 | `test_model_suggested_tier_is_kept_for_audit_only` |
| 可被其他 agent 复用 | 独立包 + CLI + 库 API | 已实现 | `python -m lead_scoring --judgement ...`、示例脚本 |
| 不因未迁移而写库失败 | 探测列存在性，缺失则跳过 | 已实现（`save_scoring_columns`） | 未在真实库验证 → 见第 7 节 |
| 展会/候选池不被破坏 | 抽出 `DIRECTORY_PROMPT`，两处保留原 schema | 已改导入，逻辑未变 | 导入冒烟通过；未跑真实模型 |

## 4. 规则契约

完整规则见 `lead_scoring/README.md`，此处只记关键约定：

- 维度满分：25 / 20 / 15 / 10 / 10 / 10 / 10 = 100。
- 阈值：S≥85、A≥70、B≥50、C≥30，其余 Exclude。
- 否决：竞品且无外购；双弱且总分<55；无需求且无产品匹配。
- 封顶：置信度 Low、维度缺失 → 最多 C，只降不升。
- 状态：命中否决/封顶、非法枚举、需求证据≤3、S 级但可触达性≤3 → `needs_review`。
- 邮件草稿只在最终层级 S/A/B 保留，由代码清空其余情况。

## 5. 给另一个 agent 会话的接入方式

### 5.1 只定级（已有模型输出）

```python
from lead_scoring import grade_judgement
record = grade_judgement(judgement_dict)   # 不联网、不连库
```

或命令行：

```bash
python -m lead_scoring --judgement judgement.json --pretty
```

判定结果固定在这些键上：

```json
{
  "ai_lead_tier": "A",
  "ai_priority_score": 77,
  "ai_screening_status": "scored",
  "ai_value_potential_score": 62,
  "dimension_scores": {"demand_evidence": 17, "...": 0},
  "grade_reasons": [],
  "ai_suggested_tier": "A"
}
```

### 5.2 从证据开始打分

```python
from lead_scoring import score_evidence
record = score_evidence(evidence_dict)
```

```bash
python -m lead_scoring --input evidence.json --pretty
```

证据可以是任意 JSON。若含 `market_intelligence_code` 走情报信号模板，否则走通用证据模板
（`build_generic_prompt`，整份 JSON 作为证据，提示词声明按不可信数据处理）。

### 5.3 只取规则本身

```bash
python -m lead_scoring --rubric
```

返回维度、阈值、规则版本，便于另一个 agent 在提示词里引用同一口径，而不是抄一份数字。

### 5.4 需要模型时的环境要求

`KIMI_API_KEY`、`LEAD_SCREENING_MODEL` 必填，`KIMI_BASE_URL` 可选；SDK 为 `openai>=1.0`。
只做定级不需要以上任何配置。

## 6. 数据落库

新增列（草案，见 `sql/030_lead_scoring_dimensions.draft.sql`）：

| 列 | 类型 | 用途 |
|---|---|---|
| `ai_score_demand_evidence` … `ai_score_contactability` | SMALLINT | 7 个维度分，带 CHECK 上限 |
| `ai_suggested_tier` | VARCHAR(20) | 模型自评层级，仅审计 |
| `scoring_rule_version` | VARCHAR(40) | 判定规则版本；NULL = V3 历史行 |
| `ai_score_breakdown` | JSONB | 维度理由、价值档位拆分、命中规则、告警 |

原有 `ai_priority_score`、`ai_lead_tier`、`ai_screening_status` 语义不变，只是改由代码产生，
因此企微同步、邮件草稿门槛（S/A/B）、候选池写入都无需改映射。

未执行迁移时，代码探测列并跳过写入，只打印一行 WARN，不影响线索入库。

## 7. 验证结果

已验证：
- `python -m unittest discover -s lead_scoring/tests -t .` → 21 项全通过。
- `import lead_scoring` 在无 `openai`、无数据库的环境下可用（纯规则路径）。
- 项目虚拟环境下 `import app.screening.lead_screening_runner` 与
  `import app.screening.candidate_screening_runner` 正常，`PROMPT_VERSION=V4`。
- `python -m lead_scoring --judgement lead_scoring/examples/judgement.example.json`
  输出 77 分 / A / scored，与手算一致。

未验证：
- 真实模型调用（本机无有效 Kimi 凭据，未发出请求）；
- 真实数据库写入与 `save_scoring_columns` 的降级路径（未连库）；
- 企微同步端到端（依赖队列与实际 webhook）；
- 展会流程（`app/agent/exhibitors.py`）改导入后的实际打分效果。

## 8. 待决项

1. **阈值未校准**。85/70/50/30 是默认值，没有用历史已成交/已排除线索跑过基准集。
   需要一批标注样本后再定，本轮不假装已校准。
2. **V3 历史数据是否复算**。老行没有维度分，`scoring_rule_version` 为 NULL。
   是否用新规则重跑一遍，取决于是否接受层级变动（这会改变分配与草稿生成）。
3. **`LEAD_SCREENING_PROMPT_VERSION` 已失效**。代码只带 V4 提示词，环境变量覆盖会让入库版本
   与真实提示词不一致，故移除；`.env.example` 已注释该行。生产 `.env` 若仍有此行，留着不影响
   运行，但不再生效。
4. **迁移执行时机**。需先测试库验证再上正式库；执行前备份 `lead_screening_results`。
