# MYATOM 原生 Harness 单项实验与架构对照

工作台在独立的本地服务进程中安装实验适配器，调用 MYATOM 原生工作流、模型网关、构建器与预览。所有模型阶段共用同一 run 的预算和数据库计数。原生单 Agent 产品源码和部署由上游仓库管理。[本轮结果](../../evaluations/agent/myatom/2026-12-04-harness/report.md) · [本地依赖和启动方式](../../subjects/agents/myatom/README.md)

## 回放计划与还原 N02

在工作台根目录运行。需要可导入上游依赖的 Python。压缩夹具包含 56 份历史创建类计划的最后一次输出及澄清记录、一个已批准计数器版本的清单和文件。还原程序验证文件 SHA-256，生成仅供读入的 SQLite 表。请为一次还原使用新目录。

```powershell
$repo = 'D:\projects\my-atom-demo'
$inputs = '.work/replay-inputs-new'
python experiments/native_harness/restore_inputs.py $inputs
python experiments/native_harness/plan_replay.py $repo $inputs .work/plan-replay-new.jsonl
```

`calibrate.py` 对新旧浏览器探针运行有标签的正反控件，也可重放本地上一轮版本。参数依次是上一轮原始结果根目录、同轮服务数据库根目录、输出 JSONL。只有对照样例时可以传空目录，报告中注明历史版本回放数为零。浏览器依赖为工作台锁文件指定的 Playwright 与 Chromium。`holdout.py` 可单独检查选择适配器时未使用的样例。`clarity.py` 调用原生模型网关，模型配置来自上游本地环境。`faults.py` 复制一份已有版本的原生 SQLite 数据库，在副本的版本读取上注入故障。

## 运行 120 个题次

准备与上游模板锁文件匹配的 npm 缓存，传入 npm 缓存的 `_cacache` 子目录。准备本地模型设置和浏览器环境，使用新的工作目录和数据目录。下例使用本机已有缓存。矩阵默认九个并发服务；`--jobs` 控制并发。N02 的六次运行均恢复同一基线。再次运行相同路径会跳过已有结束记录，重新开实验请使用新目录。

```powershell
$work = '.work/native-matrix-new'
$data = Join-Path $env:TEMP 'native-matrix-new'
$cache = Join-Path $env:TEMP 'myatom-native-batch-dec03-v1/npm-cache/_cacache'
$env:PLAYWRIGHT_BROWSERS_PATH = Join-Path $env:TEMP 'myatom-workbench-browsers'
$env:APP_ENV = 'local'
python experiments/native_harness/matrix_native.py $repo --intent --work $work --data $data --seed-db "$inputs/seed.sqlite3" --npm-cache $cache
python experiments/native_harness/summarize.py $work $data .work/native-matrix-report
```

本机受限 Windows 宿主额外使用 `BENCH_HOST_ISOLATED=1`；Python 解释器与上游依赖路径见本轮报告。独立浏览器使用同一版本的 `preview.mjs`。试验期间逐调用 token 来自原生 `model_response` 事件；耗时取同一个 run 的开始和响应时间戳。原始数据保留每个 run、版本号、计划决策、修复和浏览器首个失败步骤，汇总时核对 120 个唯一 run 及 6 个零调用基线导入。

## 两种架构的边界

单 Agent 在澄清、计划、实现、评审之间传递自身阶段摘要。多 Agent 由规划、实现和独立评审三个角色组成，各有角色指令及私有阶段摘要；通过已确认问答、批准计划、候选代码和评审意见交接。两组均有首次候选评审、最多一次评审要求的返工，再进入相同原生源码和构建检查。部分计划会在流转到评审前终止。框架默认网关每次发起新的模型请求，角色上下文通过显式状态传递。此对照覆盖固定编排的角色分工。

## 测试跨进程角色交接

在上节的工作台根目录、Python 依赖和 Chromium 环境中运行。为新批次选择独立目录。两组共用同一模型网关和 run 级预算。多角色每次跨角色时，调用模型生成交接摘要，下一角色同时使用摘要和最多两段上下游记录；单角色直接消费阶段状态。过程隔离通过本地标准输入输出实现。运行条件与验收口径见[冻结协议](../../evaluations/agent/myatom/2026-12-04-deployment/protocol.md)。

```powershell
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:APP_ENV = 'local'
$env:PYTHONPATH = Join-Path $env:TEMP 'myatom-native-deps-dec03'
$env:PLAYWRIGHT_BROWSERS_PATH = Join-Path $env:TEMP 'myatom-workbench-browsers'
# 仅用于本地已隔离的评测宿主。浏览器在客户端进程启动，因此客户端也需要该变量。
$env:BENCH_HOST_ISOLATED = '1'
$work = '.work/deployment-comparison-new'
$data = Join-Path $env:TEMP 'myatom-deployment-comparison-new'
python experiments/native_harness/check_deployment.py $repo
if ($LASTEXITCODE -ne 0) { throw '角色交接契约检查失败' }
python -c "import sys;sys.path.insert(0,'experiments/native_harness');from calibrate import fixture,probe,NEW;assert all((probe(NEW,'bulletin',fixture('bulletin',b))['status']=='sample_checks_passed')!=b for b in (False,True))"
if ($LASTEXITCODE -ne 0) { throw '浏览器验收器对照失败' }
python experiments/native_harness/matrix_native.py $repo --deployment --intent --work $work --data $data --port 19600 --jobs 12 --npm-cache $cache --seed-db "$inputs/seed.sqlite3"
python experiments/native_harness/summarize.py $work $data .work/deployment-results --deployment
```

`drafts.py` 只读数据库，在完整初稿上复验源码和业务数据检查。`recover_review.py` 对 R1 的 N01、N03、N04、N05 中因评审截断退出的初稿执行原生检查、构建和浏览器回放，额外模型调用为零。诊断数据单独归档。
