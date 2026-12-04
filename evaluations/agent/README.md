# Agent 多轮评测

| 被测对象 | 题包与轮次 | 交付结果 | 成本与证据 |
|---|---|---|---|
| MYATOM 原生单／多 Agent | myatom/v2 · DeepSeek · 2026-12-04，每组前 20 题 × 3 | 单 Agent 21/60、多 Agent 23/60 首验通过 | 3,296,868 token。[调整报告](myatom/2026-12-04-harness/report.md) · [60 对结果](myatom/2026-12-04-harness/pairs.csv) |
| MYATOM 原生 Agent | myatom/v2 · DeepSeek · 2026-12-03 前 20 题 × 3 次 | 40/60 生成版本，30/60 通过首次验收；独立补测 N02 通过 | 原定链路 730,515 token；含补测 757,114 token。[三轮报告](myatom/2026-12-03-first20x3/report.md) · [逐题对照](myatom/2026-12-03-first20x3/by-case.csv) |
| MYATOM 原生 Agent | myatom/v2 · DeepSeek · 2026-12-03 R2 | 7/10 交付，6/10 通过首次浏览器验收，3 题停在计划校验 | 45 次调用、83,612 token。[报告](myatom/2026-12-03-r2/report.md) · [阶段明细](myatom/2026-12-03-r2/trials.csv) |
| MYATOM 原生 Agent | myatom/v1 · DeepSeek · 2026-12-03 R1 | 5/5 生成版本并打开预览，首次在线抽检 3/5 完整通过，另 2 个同版离线复验通过 | 28 次调用、123,195 token。[报告](myatom/2026-12-03-r1/report.md) · [阶段明细](myatom/2026-12-03-r1/trials.csv) |
| 独立仓库修改驱动 | repo-change/v1 · DeepSeek 单 Agent · 2026-12-03 R1 | 46/50 需求通过；驱动门禁 5/5 符合预期 | 100 次主集调用、66,342 token。[报告](repo-change/2026-12-03-r1/report.md) · [逐题结果](repo-change/2026-12-03-r1/tasks.csv) |

MYATOM 有两次小样本试跑、一次前 20 题的三轮复测和一次 120 题次架构对照记录，独立仓库修改驱动有一轮。题目、审批、调用预算、验收与计时都不同，不能从这些结果推导出跨轮提升。生成版本、行为验收、人工介入与安全处置分别计数。

[检索前意图路由与跨角色输入计量](myatom/2026-12-04-intent-rag/report.md)比较了直接检索、规则、全量模型与混合路由，并在冻结候选上拆分交接次数与上下文长度的成本。

## 添加一轮

选择对象、题包和分组，固定源码与题库版本、模型 ID、架构、预算、并发、审批规则、验收器和环境。按[原生运行说明](../../subjects/agents/myatom/README.md)或[独立驱动说明](repo-change/README.md)运行，复测用新目录。归档到 `evaluations/agent/<对象>/<日期>-r<序号>/`，附上配置、逐题与逐调用记录、验证证据、报告，并更新本表。日期相同且模型或架构不同可在轮次目录加配置后缀。

报告同时列分母、完成率、实体定位、安全事件、模型 step（多 Agent 累加）、输入输出 token、提交到终态和验收耗时；缺失指标留空并注明。将同题同配置各次结果配对，报告三次的均值及波动。相同输出经评分器修正后重放，记为该轮复验。三模型各三次、两种架构、50 题的完整对照为 900 次，单架构为 450 次。

MYATOM 新增 50 主集、10 独立、5 异常的 DeepSeek 单／多 Agent 三轮矩阵。[协议与数据入口](myatom/65-deepseek/protocol.md)

[余额中断时的 132 个有效结果、完整配对与待补清单](myatom/65-deepseek/checkpoint-report.md)

[65 题首轮完整配对、原有 80 次复测与类比估算](myatom/65-deepseek/first-round-report.md)
