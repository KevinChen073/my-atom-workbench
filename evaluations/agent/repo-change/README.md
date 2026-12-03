# 独立仓库修改驱动

本基线由根目录的 [bench.py](../../../bench.py) 组织两阶段定位和交付，使用脚本审批与独立编译、构建或浏览器断言。[来源与验收协议](../../../dataset/repo-change/v1/design.md) · [首轮归因](2026-12-03-r1/report.md)

以下命令从仓库根目录执行。使用 Python 3.10+、Node 22 和 npm 10。Windows 受限宿主若无法启动嵌套浏览器沙箱，只有外层已隔离时才设置 `$env:BENCH_HOST_ISOLATED='1'`；默认使用 Chromium 沙箱。

```sh
npm ci --legacy-peer-deps
npm ci --prefix profiles/react19 --legacy-peer-deps
npx playwright install chromium --only-shell
python catalog.py
```

## 回放和校准

验证会写回判定与耗时。在 PowerShell 把整轮复制到新目录，再回放这个副本。以下步骤均无需模型。

```powershell
New-Item -ItemType Directory -Force .work | Out-Null
Copy-Item -Recurse evaluations/agent/repo-change/2026-12-03-r1 .work/replay-r1
python bench.py verify --out .work/replay-r1
python analyze.py --out .work/replay-r1
python bench.py safety --out .work/guard
python calibrate.py
```

## 新一轮与导出

```powershell
python bench.py run --env-file D:\projects\my-atom-demo\.env --mode single --round 1 --jobs 5 --out .work/deepseek-single-r1
python bench.py verify --out .work/deepseek-single-r1
python analyze.py --out .work/deepseek-single-r1
python export_case.py M01 .cache/M01-before
python export_case.py M01 .cache/M01-after --run evaluations/agent/repo-change/2026-12-03-r1
python matrix.py --gpt-env ../gpt.env --deepseek-env ../deepseek.env --qwen-env ../qwen.env
```

用 `--ids M01 M02` 对指定题运行或回放；汇总需要全分组的验收结果。独立集给运行、验证和汇总都加 `--split holdout` 并使用新目录。矩阵默认只列计划，`--execute` 发起真实调用。校准结果写入 `.cache/controls/calibration.json`。
