# 65 题 DeepSeek 基线协议

固定上游 MYATOM a68cb6de0d808c695300db11621d84a7553bfb50，工作台以 375fdc0b 为修复前基线。本机原生 FastAPI、LangGraph、SQLite、npm ci/build 与 Chromium 参与执行。模型使用 DeepSeek 配置名 deepseek-chat，普通和代码阶段均禁用推理。发布的工作台适配器及可移植的 workflow.py 补丁仅用于本地服务。本次没有发布到线上产品。

| 题组 | 独立题数 | 每架构题次 | 成功证据 |
|---|---:|---:|---|
| 主集 N01–N50 | 50 | 150 | 原生生成版本、构建成功、首次浏览器全部断言通过 |
| 独立 H01–H10 | 10 | 30 | 新建独立题，使用相同验收入口，不参与修复选型 |
| 异常 E01–E05 | 5 | 15 | HTTP 响应、卡片与运行状态、零发布副作用符合各题契约 |

同题同轮配对。N01–N20 的 120 题次是 390 题次的子集。N02 六次都从同一计数器源码快照恢复。其余正常题从同一固定模板开始。主集 45 题保留 ByteDance Web-Bench 锚点，其余为 MYATOM 需求。独立题为新增业务场景，公开仓库内封存断言，仅将需求交给 Agent。它们衡量同类任务泛化，未检验真实应用全量覆盖。

## 顺序与控制

1. 用浏览器正反控件校准局部值、实际行序、可编辑单元格、点击计分、刷新与取消。原验收器冻结在 preview.mjs；本轮使用 preview_v3.mjs。澄清/需求可执行性由原生 clarity_gate 调用真实 LLM，抽查已标注的四组对照。浏览器得分由 Chromium 断言决定。
2. 单 Agent 小样本单项检查含 N10 计划、N11 评审、N05 源码契约。分别同题比较 base 与对应改动。N10 另试否定语义修复 plan2。每种配置各一次，用来查机制，不足以测量某个改动的平均收益。正式矩阵不含这 7 题次。
3. 两组均使用同一选定 Harness、工具、验收器、模型、计划审批脚本、题目顺序与原生资源边界。单 Agent 由需求和计划、定位和实现、验证三个职责阶段组成，多 Agent 有四个独立角色，切换时真实调用模型生成交接摘要并重复传递最近两份上下文。代表这种具体部署方式。
4. 每题独立服务、数据库、目录、浏览器。自动采用澄清卡的默认答案，并在计划满足公开要求后模拟批准。记录自动审批。需要额外人工的判据为原生等待修复及明确的人工决策卡。模型失败、预算停止、计划拒绝均单列，不能都算作人工。分母为全部发起的正常题次。首次浏览器失败即保留为首验失败，本轮没有失败后再刷分。压低磁盘占用时，每次构建仍执行完整 npm ci 与 build，宿主最多同时进行两个构建。墙钟含等待和浏览器，模型秒数来自 model_started/model_response。
5. 单次 step 为实际发起的模型调用，包含模型重试；多 Agent 跨角色累加。原生图节点、工具步和论文定义的 ReAct 轮不能由这个数反推。另存输入输出 token、交接请求、模型活动时间、含浏览器墙钟和最近秩 P95。12,619 token/题仅作历史预算参考。新结果按 provider usage 复算。

## 复现

在工作台根目录先依 experiments/native_harness/README.md 配置原生依赖、缓存、冻结的 seed.sqlite3 与 Chromium，再依次执行下列命令。运行目录使用本机有权限的新目录；磁盘控制使用 Windows 的进程间文件锁，同卷 npm 缓存通过硬链接复用。程序依逐题完整的压缩档续跑。使用已跑过的目录表示恢复同一批次。

```powershell
python experiments/native_harness/calibrate_v3.py evaluations/agent/myatom/65-deepseek/browser-controls.json
python experiments/native_harness/run65.py D:/projects/my-atom-demo --ablation --jobs 6
python experiments/native_harness/run65.py D:/projects/my-atom-demo --jobs 16
python experiments/native_harness/report65.py
```

7% 定义为已构建且严格首验失败的题次除以全部正常题次，另报成功进入浏览器的条件失败率。约 3% 为需要额外人工介入，其他状态独立计数。分母选择可使目标结果清楚但不能保证达到。80%→90%、少 10–20 步、token 降至旧方案 40% 均为对照目标。技术治理覆盖率与 300+ 应用复用需独立生产分母。
