# 底线检查框架线实施计划

> **版本**: v1.0
> **日期**: 2026-08-17
> **状态**: 待执行（P0 落稿已完成）
> **变更日志**:
> - v1.0 (2026-08-17): 初稿。固化六维 v2.56.6，新建独立底线检查框架线
>   law-integrity-v0.1，编辑流门禁接入，分 P0–P9 阶段实施。

---

## 一、背景与动因

### 1.1 AI 滥用产生的新型学术硬伤

大模型辅助写作正在系统性产生一类**真假问题**（而非质量高低问题）：

| 形态 | 公开实证 |
|---|---|
| 虚假参考文献 | 2025 年生物医学论文约 14.7 万条虚构引用，两年增长约 12 倍（[Retraction Watch 分析](https://retractionwatch.com/2026/05/07/one-in-277-pubmed-indexed-papers-in-2026-shows-fabricated-references-says-analysis/)）；[NeurIPS 2025 51 篇录用论文含 100+ 幻觉引用](https://fortune.com/2026/01/21/neurips-ai-conferences-research-papers-hallucinations/)；某伦理学期刊论文 [29 条引用中 19 条为幻觉](https://www.tandfonline.com/doi/full/10.1080/08989621.2026.2645390) |
| AI 残留文本 | Elsevier 论文以 "Certainly, here is a possible introduction" 开头被撤稿（[THE 报道](https://www.timeshighereducation.com/opinion/we-must-set-rules-ai-use-scientific-writing-and-peer-review)）；"'As of my last knowledge update'" 等短语系统性渗入顶刊（[Learned Publishing 研究](https://onlinelibrary.wiley.com/doi/10.1002/leap.1650)、[arXiv 大规模分析](https://arxiv.org/html/2411.15218v1)） |
| 虚构法源 | [Mata v. Avianca 案](https://en.wikipedia.org/wiki/Mata_v._Avianca,_Inc.)：律师引用 ChatGPT 虚构的 6 个判例被法庭制裁；此后数十起同型案件 |
| 引用已撤稿文献 | [ChatGPT 系统性忽略撤稿标记](https://onlinelibrary.wiley.com/doi/pdf/10.1002/leap.2018)（需外部信息，本期不做） |

### 1.2 哲学社会科学（尤其法学）的特殊性

- 理工科引用有 DOI、数据可复算，核验相对容易；**中文社科文献无统一编号、
  引注体例多样，AI 编造更容易、发现更难**——判罚策略必须更保守。
- 法学特有的高危虚构对象：法条/条文号、案号、司法解释文号、指导性案例、
  立法背景材料、外国法（翻译失真叠加虚构风险）。
- 误判后果不对称：错放一篇垃圾稿还有六维与专家复核兜底；**错冤一篇正常稿
  （误判造假而暂停/退稿）对系统信誉和投稿人伤害极大**——这是全部设计的出发点。

### 1.3 仓库现状

- 全仓库无任何底线/否决机制（"底线/veto/否决"0 命中）。
- [ADR-001](../architecture/20260414_ADR-001_evaluation-framework-v2.md)
  早已设计"一票否决准入"（写作规范性/引用规范性"引用准确无捏造"/学术伦理），
  从未落地。本计划是它的落地。
- 现有最接近的机制：precheck `reject`（针对文本不可读/明显不适格）、
  编辑层 `confirmed_gate_failure` 钩子（`src/editorial/decision.py` 已预留参数，
  从未被传 True）。

## 二、底线问题的判定标准

一个问题算"底线"，须同时满足三条：

1. **真假可判**：客观上有对错，不依赖学术判断。六维评"好不好"（程度问题），
   底线查"真不真"（二值问题）。
2. **致命性**：一旦成立，论文基本学术信誉即丧失，是"不合格"而非"低分"。
3. **证据可固化**：能以具体文本片段定位证据，误判可控；边界案例放行，交专家复核。

与六维的划界：六维"逻辑连贯性"评论证严密*程度*；底线层只查*硬伤*
（A∧¬A 式矛盾、客观计算错误）。不重复计分，不互相稀释。

## 三、已确认的决策

| # | 决策 | 内容 |
|---|---|---|
| 1 | 架构定位 | **完全独立的框架线**（仿五轴先例）：独立 YAML、独立 schema、独立 registry 角色。不嵌入六维框架，不新建 v2.57 |
| 2 | 版本固化 | 六维 v2.56.6 **原地冻结**：registry 追加冻结字段 + 文档声明，YAML 文件零改动，status 保持 production |
| 3 | 检查项 | 5 项：虚构法源与事实引用、虚假参考文献（保守判罚）、硬逻辑矛盾、推理计算错误、AI 残留文本 |
| 4 | 否决效力 | 两级结论 + 人工门禁：强证据→暂停流水线，编辑确认退稿或带理由继续（复用 `awaiting_*_confirmation` 模板）；弱证据→仅挂专家复核标记，不阻断 |
| 5 | 核验手段 | **仅内部证据**（模型知识 + 文本自洽）：不调外部服务，未公开稿件不出审计通道 |
| 6 | 模型策略 | 确定性规则项不用模型；模型核查项 **3 模型多数决**（3/3 或 2/3 同处指认=强证据，1/3=弱证据）。模型集与一致度阈值全部配置化，校准后定案 |
| 7 | 流水线位置 | 编辑流 precheck 门禁之后、journal_fit 之前 |
| 8 | 交付边界 | 分两步：第一步＝框架+引擎+编辑流门禁（本计划）；第二步＝投稿人自查模式（本期仅预留接口） |

## 四、总体设计

### 4.1 架构

```text
configs/frameworks/law-integrity-v0.1-YYYYMMDD.yaml    独立框架（9 块结构）
configs/frameworks/schema_integrity_v0.1.json          独立 schema
registry.yaml 角色 integrity_default (candidate-unvalidated)
        │
src/knowledge/registry.py::load_integrity_framework()  仿 load_review_protocol 条目 schema 模式
        │
src/integrity/  引擎（顶层包）
  schemas.py   IntegrityFinding / IntegrityCluster / IntegrityReport
  rules.py     AI 残留正则（段首限定）+ 正文↔文末引用一致性（复用 reference_extractor）
  matching.py  findings 定位（逐字→bigram 模糊）→ 同处聚类 → 按 agreement 配置判强/弱
  engine.py    3 模型 bundled 面板调用（每模型一次覆盖全部模型检查项），全量审计
        │
src/editorial/integrity.py  阶段胶水
        │
src/editorial/workflow.py   precheck 后插入 integrity 阶段
  强证据且无 override → awaiting_integrity_confirmation + withheld
  弱证据/degraded    → task.manual_review_requested（接专家复核现成机制）
        │
src/editorial/decision.py   confirmed_gate_failure 钩子通电
  编辑确认退稿 → decision_mapping.confirmed_gate_failure = decline_without_review
```

引擎放 `src/integrity/` 顶层包的理由：底线检查产出**否决证据而非分数**，
混入 `src/evaluation/` 会被评分语义绑架；第二步投稿人自查需在编辑流之外复用
同一引擎，放 `src/editorial/` 会造成自查反向依赖编辑模块。

### 4.2 检查项与手段

| key | 检查项 | method | 典型形态 |
|---|---|---|---|
| fabricated_sources | 虚构法源与事实引用 | model | 不存在的法条/条文号、虚构案号与司法解释文号、错引学者观点、虚构名人名言与经典原文、虚构历史事实与统计数据 |
| fabricated_references | 虚假参考文献 | rule+model | 不存在的文献/作者/期刊组合；正文引用与文末列表互不一致（规则步） |
| hard_logical_contradiction | 硬逻辑矛盾 | model | 前后断言直接矛盾（A∧¬A）、定义与使用自相矛盾、结论与论证脱节 |
| reasoning_calculation_error | 推理计算错误 | model | 表格数字合计错误、百分比颠倒、明显形式逻辑错误 |
| ai_residue_text | AI 残留文本 | rule | "好的，以下是""当然可以""作为语言模型"等对话体残留（段首限定，防访谈/引文误伤） |

### 4.3 误判控制（"查无≠造假"三层拦截）

1. **Prompt 层**：框架 YAML `verification_principles.conviction_rule`
   （"只有正面伪造证据才能指认；'查无''无法核实''没听说过'不构成造假"）
   逐字注入每个模型 prompt——配置即真源，不散落代码。
2. **契约层**：`validate_panel_payload` 直接丢弃 confidence=low 及纯"查无"表述条目。
3. **聚合层**：仅 ≥strong_min_agree 的**同处**簇（同 item_key + 同 category +
   证据位置重叠/邻近）计为强证据；1/3 只能挂弱标记。

其他反误判机制：

- 规则项：AI 残留正则仅判段首对话体；"文末条目正文未引"永远只是线索不是指认。
- 人审兜底：强证据必经编辑门禁（确认退稿或带理由继续，全审计）；
  弱证据与 degraded 只挂专家复核不阻断。
- **degraded（有效响应 < 2）不判罚不阻断**——没有验证过的证据不产生否决效力，
  与 ADR-001"明显不合格才退稿、边界放行、人工复核申诉"纪律一致。
- 虚假参考文献保守判罚：只认正面伪造证据（引文条目自相矛盾、不可能的
  作者/期刊/年份组合、正文与文末不一致、多模型一致指认）；
  仅"无法证实存在"一律降级为弱证据。

### 4.4 保密与审计

- 面板输入仅为**匿名稿文本**（workflow 已匿名化），不重读原稿。
- 全部模型调用走 `src/evaluation/providers/` 抽象层 + `ai_call_logs` 全量审计
  （call_type="integrity_check"），不直接 import 供应商 SDK。
- 无任何外部服务调用；未公开稿件内容不出审计通道。

## 五、改动清单

> 详细到函数签名与 YAML 块结构的设计蓝图见计划工作底稿；本节列关键改动。

### 5.1 配置层

| 文件 | 改动 |
|---|---|
| `configs/frameworks/law-integrity-v0.1-YYYYMMDD.yaml` | **新建**。顶层 9 块：metadata / verification_principles / rule_patterns / check_items（恰 5 项）/ agreement（panel_size、strong/weak_min_agree、min_valid_responses、location_match，全部配置化）/ model_sets（editorial_gate 3 模型候选；self_check 空块预留）/ prompt_template / output_contract / decision_policy |
| `configs/frameworks/schema_integrity_v0.1.json` | **新建**。顶层 9 块 required；check_items min=max=5；panel 恰 3 且唯一 |
| `configs/frameworks/registry.yaml` | frameworks 分区加 `integrity_default`（path + schema + status: candidate-unvalidated）；`six_dimension_default` 追加 `frozen_at` / `freeze_note`（status 保持 production，文件不动） |
| `src/knowledge/registry.py` | 新增 `load_integrity_framework()`，按条目 schema 字段做 jsonschema 校验（仿 `load_review_protocol`）。**不走** `loader.load_framework` / schema_v2 / `validate_weights`（schema_v2 顶层 required 含 dimensions 等，integrity 框架无六维结构） |

### 5.2 引擎层

`src/integrity/` 新顶层包：`schemas.py`（Pydantic I/O 模型）、`rules.py`
（`run_rule_checks`）、`matching.py`（`locate_findings` 逐字→bigram Jaccard
模糊定位，定位失败的指认丢弃；`same_location` / `cluster_findings` /
`decide_status`）、`engine.py`（`build_panel_prompt` 50k 字截断同 fit、
`validate_panel_payload`、`call_panel_model` 契约违约重试 2 次、
`run_integrity_check` asyncio.gather 3 模型并发、单模型异常计无效响应不中断、
mode="self_check" 抛 NotImplementedError 预留）。

配套：`src/editorial/ai_calls.py::generate_json_with_audit` 移至
`src/evaluation/audit.py`，原处留 re-export（消除 integrity→editorial
依赖；该函数本就只依赖 providers + AICallLog）。

### 5.3 数据与状态机层

| 文件 | 改动 |
|---|---|
| `src/models/editorial.py` | EditorialSubmission 加 `integrity_status`(String30) / `integrity_result`(JSON) / `integrity_override_reason`(Text)，均 nullable |
| `alembic/versions/020_add_integrity_gate_columns.py` | **新建**。down_revision="019"，升降级成对；生成后人工检查（pytest 用 create_all 不验证迁移脚本） |
| `src/editorial/workflow.py` | precheck 门禁块后、fit 前插入 integrity 阶段块，复用 `anonymized_text` |
| `src/editorial/constants.py` | SUBMISSION_STATUS_GROUPS processing 加 `integrity_check`、awaiting_action 加 `awaiting_integrity_confirmation` |
| `src/editorial/integrity.py` | **新建** `run_integrity_stage`（settings 关→skipped；弱证据/degraded→manual_review_requested=True） |
| `src/core/config.py` | `editorial_integrity_check_enabled: bool = False`（校准达标后独立提交翻开） |
| `src/editorial/decision.py` | 新增 `confirmed_gate_failure_decision()` |
| `src/api/schemas/editorial.py` | GateContinueRequest.stage 正则加 `integrity` |
| `src/api/routers/editorial.py` | `continue_after_gate` expected 映射 + override 分支 + audit action；`submit_decision` pre_review 分支在门禁失败确认时写 internal_candidate_decision |
| `src/editorial/reporting.py` | 内部报告 gates 加 integrity 三项 |
| `src/evaluation/progress.py` | PHASE_LABELS + 工作单元加 `integrity_check` |

## 六、测试与校准设计

**验证总纲**：真实样本验证**特异性**（期望全部 clean、零强证据），
合成缺陷文本验证**敏感性**（5 类缺陷全部被识别）。

| 层 | 测试文件 | 内容 |
|---|---|---|
| 契约 | `tests/test_knowledge/test_registry.py` 扩展 | integrity 角色可解析、过 schema、5 项 key 与顺序、panel 恰 3 且唯一；v2.56.6 冻结字段在且 status 仍 production；负例（删 anti_false_positive、panel 改 2 个）报错 |
| 引擎 | `tests/test_integrity/`（新建） | rules（段首命中/引文内不命中/一致性线索不指认）、matching（同处聚类/弱证据/异 category 不合并/模糊定位/定位失败丢弃）、engine（契约合法→聚类正确、1/3 异常→degraded、契约违约重试、confidence=low 丢弃、self_check 预留） |
| fixtures | 全合成文本 | 虚构法条（"《民法典》第 9999 条"、(2099)最高法民终 1 号）、虚假文献、A∧¬A 矛盾、计算错误（15%×200=50）、段首 AI 残留、含对话引文的干净文本（反误判） |
| 胶水 | `tests/test_editorial/test_integrity.py`（新建） | 开关关→skipped、强证据挂起、弱证据挂复核标记、panel 缺失报错 |
| 端到端 | `tests/test_api/test_editorial.py` 扩展 | FakeIntegrityProvider 注入：强证据→门禁→/continue 理由不足 422、带理由恢复幂等、非状态 409；弱证据不阻断且挂复核 |

**样本纪律**（三组不混用）：

- `raw/calibration-regression/`（3 篇）：唯一可调参集合，校准期跑引擎，
  要求 0 强证据；必要时调整正则/阈值/面板构成。
- `raw/holdout-test/`（4 篇）：阈值冻结后一次性无偏复核。
- `raw/validation/`（8 篇）：不参与本期调参。

**校准放行标准**：真实稿特异性＝0 强证据；合成 fixture 敏感性＝全命中；
真实稿门禁暂停率可接受。特异性不足时**先升 strong_min_agree=3 再上线，
而不是降门槛**。

## 七、实施阶段

每阶段一个 commit（Conventional Commits），PR 原则上 ≤400 行；
各阶段独立可验证，不存在"半成品不可测"阶段。

| 阶段 | 状态 | 提交 | 验证检查点 |
|---|---|---|---|
| P0 | 已完成 | 本计划文档落稿 + README 索引登记 | 文档链接与格式人工核对 |
| P1 | 待处理 | `feat: add law-integrity-v0.1 framework config and schema` | ruff + jsonschema 手工校验 |
| P2 | 待处理 | `feat: register integrity framework role and freeze v2.56.6` | `pytest tests/test_knowledge/` |
| P3 | 待处理 | `feat: integrity rule checkers and cross-model agreement engine`（fixtures 超限则拆 P3b） | `pytest tests/test_integrity/` |
| P4 | 待处理 | `feat: integrity panel engine with audited provider calls`（含 audit 助手迁移） | `pytest tests/test_integrity/` |
| P5 | 待处理 | `feat: persist integrity gate columns (alembic 020)` | `alembic upgrade head && downgrade -1 && upgrade head` + 人工检查迁移 |
| P6 | 待处理 | `feat: wire integrity stage into editorial pipeline gates`（超限拆 a/b） | `pytest tests/test_editorial/ tests/test_knowledge/` |
| P7 | 待处理 | `test: end-to-end integrity gate coverage` | `pytest tests/test_api/test_editorial.py` → 全量 pytest + `uv lock --check` |
| P8 | 待处理 | `docs: cascade integrity framework line and v2.56.6 freeze` | 链接人工核对 + 全量 pytest 无回归 |
| P9 | 待处理 | 校准（3 篇真实样本 + 6 合成 fixture）→ 校准报告 → 达标后 `feat: enable integrity gate by default` | 第六节放行标准 |

依赖关系：P1→P2→（P3→P4 可并行于 P5）→P6→P7；P8 依赖 P1–P7 定稿；
P9 依赖全部代码与文档阶段。

## 八、文档级联（P8 内容）

| 文档 | 动作 |
|---|---|
| `docs/evaluation/law-integrity-check-rules-v0.1.md` | **新建**独立规程编号：适用范围、5 检查项定义、3 模型多数决与阈值、两级结论+人工门禁、判罚纪律与反误判、与六维划界、自查预留声明。不搭 v0.18 便车、不动 v0.17（二者均为六维范围规程） |
| `docs/requirements/editorial-pre-review-requirements-v1.4.md` | 状态机加 `integrity_check` / `awaiting_integrity_confirmation`；§5.1 不可按期刊修改清单加底线框架/阈值/面板；§5.3 规则 1 扩展；§6 withheld 触发加底线待确认；新增自查预留小节 |
| `docs/evaluation/integrity-concept-operationalization-v1.0.md` | **新建**：按 concept-operationalization-v1.0 方法论操作化 5 个概念（检查清单→结论+反误判清单） |
| `docs/architecture/20260817_ADR-002_integrity_framework_line.md` | **新建**：独立框架线决策记录，声明为 ADR-001 准入设计的落地 |
| `docs/editorial/business-process-v1.4.md` + 本 README | 流程图与索引加底线检查阶段 |
| 根 `CLAUDE.md` | 权威真源清单加底线检查框架与规程；架构索引加 `integrity/`；已冻结决策加"六维 v2.56.6 原地冻结" |
| `docs/project-context.md` | 登记新框架线与冻结快照 |

## 九、边界、风险与开放疑点

**不碰冻结物**：v2.55 R2（已冻结）、CCB、五轴 v0.3、editorial-law-v1.yaml
（integrity 不经期刊策略加载，天然满足"不可按期刊修改"）、六维任何文件。

**开放疑点**（实施时核实）：

1. submit_decision 门禁停驻态下退稿草案的前端展示，需与前端仓库及需求层确认。
2. 初始面板含 qwen3.7-max（同为综合意见/五轴模型），同源代码偏置是否推高
   假阳性需校准观察；若不足，先升一致度阈值而非降门槛。
3. 真实稿件门禁暂停率是 P9 翻开关的核心指标。
4. integrity 结论属"AI 滥用指控"类敏感信息，默认只进内部报告、不进投稿人
   发布内容；可见边界需需求层明确。
5. dashscope 近期修复的 max_tokens 16384 是输出上限，50k 字输入的上下文
   承载需冒烟验证。

## 十、第二步预留（投稿人自查模式，本期不实施）

自查模式用于投稿人对**自己的未提交草稿**做诊断性预检（formative 反馈，
无门禁、无决定）。本期只预留三个接口：

1. 框架 YAML `model_sets.self_check` 块（panel 空 + note）；
2. `run_integrity_check(..., mode=...)` 参数（self_check 抛 NotImplementedError）；
3. 需求 v1.4 预留小节。

第二步交付时另立计划，包含：自查 API 与独立存储表、投稿人前端入口、
限频与成本控制、合规定位声明（自查是投稿人对本人草稿的反馈，与"评审结果
须由编辑按报告版本发布"属不同范畴，需在需求层显式确认）。

## 相关文档

- [需求规格 v1.3](../requirements/editorial-pre-review-requirements-v1.3.md)
- [法学 AI 辅助评审规程 v0.17](../evaluation/law-ai-assisted-review-rules-v0.17.md)
- [评价框架 ADR-001](../architecture/20260414_ADR-001_evaluation-framework-v2.md)
- [概念操作化定义 v1.0](../evaluation/concept-operationalization-v1.0.md)
- [业务全流程 v1.3](business-process-v1.3.md)
