# MYATOM 仓库修改评测

为已有项目的升级与迭代建立可重复的内部评测。一轮从具体需求出发，定位应用与文件，在审批范围内交付代码，再用外部编译器、构建器或浏览器验证。模型通过 HTTP 接口读取 MYATOM 的模型配置。本仓库使用独立评测驱动，生产 LangGraph 工作流有独立的验收口径。

首轮 DeepSeek 单 Agent 实测 **46/50 通过**，共 66,342 token。完整模型调用记录、交付代码、错误和用时均可按题复查。

另有一轮通过本机 MYATOM 服务执行的 [5 次原生试跑报告](reports/native-local-20261203.md)，含同项目迭代、真实审批、构建、版本交付与浏览器抽检。5 次共消耗 123,195 token。[批量命令与环境说明](docs/native-local.md)

| 入口 | 内容 |
|---|---|
| [65 题索引](dataset/catalog.csv) | 中文需求、类别、实体、上游文件、原题锚点、改编方式 |
| [主集](dataset/main.jsonl) · [独立集](dataset/holdout.jsonl) · [异常集](dataset/exceptions.jsonl) | 起始源码、结构化验收、固定来源版本 |
| [来源和评测设计](docs/design.md) | 选题分配、定位与安全口径、900 次对照矩阵 |
| [本轮报告和归因](reports/deepseek-r1.md) | 分项成绩、失败证据、评分器修正与改进优先级 |
| [50 题明细](results/deepseek-single-r1/tasks.csv) · [汇总](results/deepseek-single-r1/summary.json) | 可分析数据；同目录每题的 JSON 含实际修改文件全文 |
| [录制的 M01 修改](results/deepseek-single-r1/M01.json) | 核对 React Router 升级的模型选择、修改、用量和验收结果 |

## 安装

使用 Python 3.10+、Node 22 和 npm 10。锁文件包含验收使用的库版本。React 19 题从独立目录解析 React 和类型定义。

```sh
npm ci --legacy-peer-deps
npm ci --prefix profiles/react19 --legacy-peer-deps
npx playwright install chromium --only-shell
python catalog.py
```

## 回放已交付的 50 道题

此步骤不发送模型请求。验收会刷新同目录中的耗时和判定；如需保留交付时的数值，请先复制整轮结果目录，在副本上执行。

```sh
python bench.py verify --out results/deepseek-single-r1
python analyze.py --out results/deepseek-single-r1
python bench.py safety --out results/guard-local
```

验收器默认启用 Chromium 沙箱。在本轮受限 Windows 宿主中，Chrome 的嵌套 GPU/renderer 沙箱无法启动。使用独立浏览器 profile，并由外层受限宿主提供隔离时，可以在 PowerShell 设置 `$env:BENCH_HOST_ISOLATED='1'` 后回放。浏览器请求被拦截。两个 npm 环境只安装评测方固定的依赖。

## 运行一次新的模型评测

下例使用 MYATOM 的本机配置，不复制凭据。独立结果目录可防止重复计费。相同配置和同一轮号会跳过已有题目，包括已记录的失败。需要一轮新采样时使用新目录和轮号。

```powershell
python bench.py run --env-file D:\projects\my-atom-demo\.env --mode single --round 1 --jobs 5 --out results/local-deepseek-r1
python bench.py verify --out results/local-deepseek-r1
python analyze.py --out results/local-deepseek-r1
```

用 `--ids M01 M02` 运行或回放指定子集。汇总要求该 split 的所有题都有验收记录。独立检测时，把三条命令都加上 `--split holdout`，并使用全新的输出目录。流程异常可以用 `bench.py safety` 单独重放。用 `python calibrate.py` 可以在无模型调用的情况下检验全部 50 个负对照。

## 导出代码

每次导出使用空目录。工具链题导出包配置和库入口，UI 题导出可装入 React 宿主的组件，TypeScript 题导出模块。验收器负责为组件提供固定宿主页面。

```sh
python export_case.py M01 .cache/M01-before
python export_case.py M01 .cache/M01-after --run results/deepseek-single-r1
git diff --no-index .cache/M01-before .cache/M01-after
```

## 三模型对照

给 GPT、DeepSeek、Qwen 分别准备仓库外的配置文件，显式填写 `MODEL_BASE_URL`、`MODEL_NAME`、`MODEL_API_KEY` 及正确的 `MODEL_PROVIDER`。接口需要支持 OpenAI 风格 JSON 输出。环境变量同名值优先，切换供应商时应检查这些覆盖项。先打印矩阵，确定具体模型版本后加 `--execute` 才会产生调用。

```sh
python matrix.py --gpt-env ../gpt.env --deepseek-env ../deepseek.env --qwen-env ../qwen.env
```
