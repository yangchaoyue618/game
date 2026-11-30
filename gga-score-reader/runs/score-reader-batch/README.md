# 整局测量批 — 部署说明（魔搭 CPU 实例）

测冻结 v0 agent（`runs/v0-submit/agent.py`）在四款样例游戏上的**整局**分数，
为 GGA v0.2 的本地整局分基线打底。score reader 已修好（见
`../score-reader-fix.md`）：三款游戏的读分器已验证，cavebots 暂无 reader。

## 文件

- `run_full_games.py` — 批脚本：四款各跑满整局（默认 10 分钟游戏时间），
  断点续跑（某款已出分即跳过），每局结果落盘即写。
- `aggregate.py` — 汇总：每款 raw_best、reference/floor、归一化分、4 款均值。
- 本文件 — 部署说明。

## 部署（实例上，`gga/` 目录内）

1. **取官方数据包**（本 push 不含数据集：`assets/` 22MB 含二进制，不进快照推送）：
   `kaggle competitions download -c generalist-gaming-agent` 后解压，
   得到 `gga/`、`assets/`、`games.json`、`assets.sha256`、`kit/`。
   （Kaggle 凭证由部署人处理；本任务不碰凭证。）
2. **覆盖改动文件**（从本 push 的 `gga-score-reader/gga/` 复制到解压出的 `gga/`）：
   `gga/gateway.py`、`gga/runner.py`、`gga/readers/__init__.py`、
   `gga/readers/pause.py`（新增）。
   这 4 个文件是相对官方 zip 的全部改动（`diff` 已核对）。
   **不要**覆盖 `submission/agent.py`——那是 v0.1 线的 live 策略；批脚本用的是
   冻结副本 `runs/v0-submit/agent.py`，须另行放到位（它不在官方数据包里，
   在本机 `runs/v0-submit/agent.py`，sha256 以 `1f7f5d1b` 开头）。
3. **建环境**：按 `SETUP.md` 建 venv、装依赖、装 Playwright Chromium；
   `python -m gga.assets verify` 应通过（`assets/` 与 `assets.sha256` 一致）。
4. **冒烟**（1 分钟 off_line，确认 reader 出分）：
   `xvfb-run -a .venv/bin/python -m gga.runner --game off_line --minutes 1 --agent runs/v0-submit/agent.py --out runs/smoke-1min`
   应得 score ≈ 0.0218、raw_best 17。
5. **跑批**（后台长跑，约 4–5 小时；不要在前台跑）：
   `setsid nohup xvfb-run -a .venv/bin/python runs/score-reader-batch/run_full_games.py --out runs/full-games-v0 > runs/full-games-v0.log 2>&1 < /dev/null &`
   恢复：同一命令重跑即可，已出分的款自动跳过。
6. **汇总**：`.venv/bin/python runs/score-reader-batch/aggregate.py --run runs/full-games-v0`。

## 预计墙钟（顺序跑）

本地实测渲染速度（4 核）：off_line 0.99x、asteroid ~0.15x、blarglike 0.089x、
cavebots 0.33x（空闲，战斗时可能更慢）。魔搭 8 核实例应更快；按本地速度算最坏：

| 游戏 | wall_s 上限 | 预计墙钟 |
|---|---|---|
| off_line | 1200 | ~10–12 分钟 |
| asteroid_capitalist | 10800 | ~70–110 分钟 |
| blarglike | 10800 | ~110–170 分钟 |
| cavebots | 7200 | ~30–60 分钟 |
| **合计** | | **约 4–5 小时** |

cavebots 的 score 在 reader 落地前为 null（聚合时计 0）；其余三款应出分。
注意实例单次会话最长约 10 小时、闲置 1 小时自动关——批跑期间保持会话活跃，
或分两段跑（断点续跑支持）。
