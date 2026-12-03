# 通过命令行运行本地 MYATOM

这个试跑使用本机 HTTP 服务的项目、运行、决策、事件和预览 API。服务端执行 MYATOM 的 LangGraph、模型网关、源码校验、构建及版本提交。批量客户端负责回答澄清和审核计划，并通过 Chromium 操作生成的预览。

上游项目为 [MYATOM](https://github.com/KevinChen073/my-atom-demo)。每轮记录实际工作树版本、关键文件哈希、模型、审批策略和服务环境。[首轮环境快照](../../../evaluations/agent/myatom/2026-12-03-r1/environment.json)

## 启动与运行

以下是 Windows PowerShell 的通用启动方式。使用已安装 MYATOM requirements 的 Python，并为每个批次创建新的 SQLite 数据目录。模型配置读取 MYATOM 仓库自己的 `.env`。

```powershell
$repo = 'D:\projects\my-atom-demo'
$env:PYTHONPATH = $repo
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:MYATOM_DATA_DIR = Join-Path $env:TEMP ('myatom-native-' + (Get-Date -Format yyyyMMdd-HHmmss))
$env:WORKBENCH_ORIGIN = 'http://127.0.0.1:18403'
$env:APP_ENV = 'local'
python -m uvicorn backend.api:app --host 127.0.0.1 --port 18403 --no-access-log
```

在第二个终端打开本评测仓库。Python 环境需要能导入 MYATOM 源码及其依赖；提前按[安装与回放说明](../../../evaluations/agent/repo-change/README.md) 安装评测仓库的 npm 依赖和 Playwright Chromium。新建输出目录，避免覆盖上次报告。Windows 受限测试宿主的浏览器设置见同一安装说明。

```powershell
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:MYATOM_DATA_DIR = Join-Path $env:TEMP 'myatom-client-imports'
python native_smoke.py --myatom D:\projects\my-atom-demo --base http://127.0.0.1:18403 --out .work/myatom-trial-new
```

2026-12-03 实测时，原项目虚拟环境所指的 Python 3.11 已经失效。本机使用系统 Python 3.14.3 和已安装的 LangGraph 依赖，SOCKS 代理模块放在临时目录，Uvicorn 从原虚拟环境的 site-packages 加载。在上述服务端环境设置后，本机实际可用的启动方式如下。构建服务使用已预热的 React 模板 npm 缓存。

```powershell
$env:PYTHONPATH = "D:\projects\my-atom-demo;" + (Join-Path $env:TEMP 'myatom-native-deps-dec03')
python -c "import sys; sys.path.append('D:/projects/my-atom-demo/.venv/Lib/site-packages'); import uvicorn; uvicorn.run('backend.api:app',host='127.0.0.1',port=18403,access_log=False,loop='asyncio',http='h11',ws='none')"
```

本机第二个终端另设 `PLAYWRIGHT_BROWSERS_PATH` 为 `$env:TEMP\myatom-workbench-browsers`，`BENCH_HOST_ISOLATED=1` 用于本次受限宿主，`PYTHONPATH` 包含上述临时依赖目录。

首题创建计数器并验证加减、归零、刷新读回；第二题用同一个访客会话和已生成版本做一步撤销迭代。首题未交付时，第二题回退成独立的太阳能仪表创建题。其余三题读取[已冻结的 MYATOM 原生示例输入](../../../dataset/myatom/v1/cases.jsonl)。整个批次最多创建五个模型运行。客户端可同时提交不同项目，当前原生服务的工作线程数为 1，各次从提交起计算的时长可能包含排队。

## 扩充后的 50 题

历史五题仍是默认命令。选新版需显式传入 `--pack v2`，给 `--ids` 可只跑指定编号。省略 `--ids` 时串行跑 N01–N50，向本地 MYATOM 发起真实模型调用。N02 应与 N01 一起选择。v2 在前置题失败时记录依赖失败，保留原题分母。

```powershell
python native_smoke.py --myatom D:\projects\my-atom-demo --base http://127.0.0.1:18403 --pack v2 --ids N06 N36 N46 --out .work/native-v2-sample
python native_summary.py .work/native-v2-sample
```

N06–N50 使用固定 React 模板和本地数据，每题独立创建项目。逐题输入、来源行号、计划检查关键词和浏览器验收动作都在 [v2 题包](../../../dataset/myatom/v2/cases.jsonl)。提交给模型的需求仅使用 prompt。浏览器按用户动作检查文字、输入值、导航、持久化、SVG 属性或实际布局。原生工作流终态、构建和浏览器抽检分别记分。

## 审批与停止

澄清卡按建议值作答。计划通过该任务的关键词和必要功能检查才自动批准；发现缺项时要求修订一次。仍有缺项就记录退回原因。每次提交使用原生 card_id、spec_version 与幂等键。模型、源码校验及构建由原生工作流决定是否重试。对于需要额外预算或人工决定修复策略的状态，本脚本立即记录等待状态，不代替用户扩额。

## 读取结果

每次一个 JSON，包含 run/version ID、流程状态、审批动作、模型尝试次数、修复轮次、逐次调用的节点和 token、版本构建和浏览器抽检结果。elapsed_seconds 从提交试跑起计至服务端状态落定；wall_seconds 还包括独立预览检查。浏览器抽检只证明记录在 checks 中的操作。check_incomplete 表示脚本没有验证完相应行为，选择器差异和产品功能缺陷需分别归因。

以下命令只读已有数据。复验会校验原版本 dist 文件的 SHA-256，在 Chromium 中重放相同文件，并生成单独的 `.recheck.json`。汇总命令生成逐任务和逐调用 CSV，提供原生数据库路径时还会按同一运行中成对的 model_started 和 model_response 事件计算模型调用耗时。

```powershell
$db = Join-Path $env:TEMP 'myatom-native-batch-dec03-v1/myatom.sqlite3'
python native_recheck.py $db evaluations/agent/myatom/2026-12-03-r1/04.json
python native_summary.py evaluations/agent/myatom/2026-12-03-r1 --database $db
```
