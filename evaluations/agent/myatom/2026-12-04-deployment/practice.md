# 单／多 Agent 的选型实践

| 来源与任务 | 观察 | 对 MYATOM 的含义 |
|---|---|---|
| mini-SWE-agent，解决真实仓库 issue | 项目用小型 Agent 循环调用 shell 操作环境，给连续的探索、修改和测试提供一个可测的基线。 | 同一页面上的定位、修改、复现可先由单一负责人连贯完成，按阶段限制材料和工具。[项目说明](https://mini-swe-agent.com/latest/) |
| Cognition，编码任务的上下文工程 | 作者用界面和角色各自实现的例子说明，任务动作中包含隐含决策，只发最初需求可能导致两个输出无法组合。这是工程分析和示例。 | 需要在 state 里显式保存已选实体、批准版本、验收语义及证据，使下一阶段能核对原始决定。[工程文章](https://cognition.com/blog/dont-build-multi-agents) |
| Cursor，长期并行编码 | 平级 Agent 自行认领任务时，锁及争抢降低吞吐。改为规划者拆任务、执行者各自实现、周期末检查后，团队在 Solid 迁移 React 的长周期实验中通过 CI 和初步检查，撰文时仍需审查。 | 同一需求内紧耦合的编辑宜串行；多个边界明确、可分别验收的子包迁移适合试并行。关键收益可以是吞吐。[工程实验](https://cursor.com/blog/scaling-agents) |
| Anthropic，Research 产品 | 子 Agent 分头查不同资料并压缩为证据。企业董事名单等可按公司分解的问题能受益。团队说明，许多编码任务有更强依赖，且 Research 的多 Agent 方案消耗更多上下文预算。 | 跨仓只读定位可按仓库并行，再向负责交付的 Agent 返回路径和证据。对同一文件持续修改要另做对照。[工程报告](https://www.anthropic.com/research/multi-agent-research-system) |
| Google Research，180 种配置的受控研究 | 并行度高的金融推理和严格顺序的规划任务呈现相反的架构收益。PlanCraft 上被测多 Agent 方案相对单 Agent 的性能下降为 39%–70%。 | 评测应按依赖强度分层，并控制预算。该研究中的百分比只对应其基准与模型。[研究报告](https://research.google/blog/towards-a-science-of-scaling-agent-systems-when-and-why-agent-systems-work/) |
| OpenAI，工程选型指南 | 建议先检验单 Agent 的能力。复杂条件难以维护、工具释义改进后仍持续选错时，可以尝试拆出独立职责。 | 为升级架构设实测触发条件，例如独立审查多救回多少题、是否产生退化、每净救回一题需要多少 token。[实践指南](https://openai.com/business/guides-and-resources/a-practical-guide-to-building-ai-agents/) |

单／多角色、单／多进程、单／多仓库是不同维度。多进程可用版本引用交接而无需大模型转述；单进程也可能持续重传长历史。对同一批准计划和候选版本反复工作的任务，先考虑单 Graph、三阶段及按需读取状态。对可独立出具证据或提交、结果可机械校验的工作，可让多个执行者分工。维护成本需要另外从接口变更数、联调时间、故障恢复时间取证。

