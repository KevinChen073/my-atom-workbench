# Agent 与研发 Skill 评测工作台

这个仓库管理持续收集的题目、被测对象，以及每轮评测留下的证据。选择题目时看目标对象和场景，查看效果时按对象和轮次进入。

| 我要做什么 | 从哪里开始 |
|---|---|
| 找题、补题、按技术改造或错误异常筛选 | [题库说明](dataset/README.md) · [全量 CSV](dataset/catalog.csv) |
| 查看被测 Agent 或 Skill 的具体版本与能力 | [MYATOM 原生 Agent](subjects/agents/myatom/README.md) · [需求与技术修改设计 Skill](subjects/skills/requirements-and-change-design/SKILL.md) |
| 查看 Agent 历轮效果、运行下一轮 | [Agent 轮次索引](evaluations/agent/README.md) |
| 对需求文档和技术修改文档做多轮评审 | [Skill 轮次索引与评测方法](evaluations/skill/README.md) |

## 目录职责

| 路径 | 保存内容 |
|---|---|
| `dataset/<题包>/<版本>/` | 来源、题目、基线、分组与验收材料。全量索引用同一编号关联 |
| `subjects/agents/`、`subjects/skills/` | 可定位的被测对象。MYATOM 指向上游与本地服务入口，研发 Skill 固定为仓库内文本 |
| `evaluations/agent/<对象>/<日期>-rN/` | Agent 原始运行、调用、验收、成本、复验和归因报告 |
| `evaluations/skill/<对象>/<日期>-rN/` | 每轮两份文档、评分证据、流程轨迹、用量和归因；首轮真实运行后建立 |
| 根目录脚本和 `profiles/` | 已有 CLI、独立验收和固定依赖环境。[运行与回放](evaluations/agent/repo-change/README.md) |

## 当前基线

[65 题首轮对照结果](evaluations/agent/myatom/65-deepseek/first-round-report.md) · [前 20 题三轮与单项试验](evaluations/agent/myatom/65-deepseek/checkpoint-report.md) · [65 题 DeepSeek 冻结协议](evaluations/agent/myatom/65-deepseek/protocol.md) · [模型选型口径](evaluations/agent/myatom/65-deepseek/model-selection.md)

当前题库共 180 个用例，包含 65 个仓库修改与流程用例、65 个 MYATOM 原生用例和 50 个研发 Skill 用例。复用同一业务需求的不同交付分别计数。

- MYATOM Harness 校准与原生架构对照完成 120 次真实运行。单 Agent 21/60、多 Agent 23/60 首验通过，共 3,296,868 token。[调整报告](evaluations/agent/myatom/2026-12-04-harness/report.md)
- MYATOM 原生 N01–N20 各测三次，同轮依赖下 40/60 生成版本、30/60 首验通过，4 道三轮全过。补齐一次 N02 后，60 次实际运行共 757,114 token。[20 题三轮结果与归因](evaluations/agent/myatom/2026-12-03-first20x3/report.md)
- 新版 MYATOM 原生题实跑 10 道，7 个版本交付，6 道通过首次浏览器验收，共 83,612 token。[10 题结果与失败归因](evaluations/agent/myatom/2026-12-03-r2/report.md)
- 首轮 MYATOM 原生试跑完成 5 次，共 123,195 token。5 个版本均构建成功并打开预览，首次在线抽检通过 3 个，另 2 个经同版复验通过。[原生报告](evaluations/agent/myatom/2026-12-03-r1/report.md)
- 独立代码修改驱动完成 50 个主集任务，46 个通过，共 66,342 token；另有 5 个门禁异常回放。[代码修改报告](evaluations/agent/repo-change/2026-12-03-r1/report.md)
- 研发 Skill 已定义双文档交付、50 个设计用例和评审标准，历史实测轮数为 0。[首轮操作与评分口径](evaluations/skill/README.md)
