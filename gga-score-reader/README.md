# GGA score reader — 本地读分器修复 + 整局测量批

Kaggle Generalist Gaming Agent：本地 harness 本来没有 score reader，所有
episode.json / steps.jsonl 里的 score、raw_best、state 全是 null，本地分只能
靠肉眼读终帧画面（而终帧 ≠ 整局最佳分）。本目录是修复 + 整局测量批。

## 原因（一句话）

`gga/readers/__init__.py` 的 `READERS` 是空字典——读分器被官方从参赛者数据包
扣下，本地 kit 从来就没有；接线（gateway /stop → runner → episode.json）
本身是通的，只是上游永远返回 None。完整证据链见 `runs/score-reader-fix.md` §1。

## 改了什么（相对官方数据包 `generalist-gaming-agent.zip` 的 diff）

| 文件 | 改动 |
|---|---|
| `gga/readers/__init__.py` | 新增三款 Reader：off_line（`Math.floor(score/10)`）、asteroid_capitalist（模块内 `x.score`）、blarglike（`global.gmlplayer_score`）。cavebots 未注册（无干净 JS 信号，见下）。 |
| `gga/readers/pause.py` | 新增：无操作实现（本地 reader 不需要暂停游戏）。 |
| `gga/gateway.py` | `create_app` 接受 `wall_s`，传进 `game.initialize` 的 config；main 加 `--wall-s`。 |
| `gga/runner.py` | `--wall-s` 从 CLI 贯通到 gateway（`run_episode` / `run_game` / `_launch_gateway`）。 |

未动的：`runs/v0-submit/agent.py`（冻结 v0，sha256 `1f7f5d1b…`）、
`submission/agent.py`（v0.1 线）、`gga/scoring.py`、`gga/game.py`、
`gga/gateway.py` 的 /stop 逻辑。

## 本地验证（2026-11-30，冻结 v0 agent，1 分钟短局）

| 局 | score | raw_best | 备注 |
|---|---|---|---|
| off_line | 0.02177 (= 17/781) | 17 | raw_best = steps 最大值 = best_by_minute [17] |
| asteroid_capitalist | 0.07465 (= 430/5760) | 430 | 与 steps 最大值一致 |
| blarglike | 0.0 | 1 | 正确：raw_best 1 = floor 1，(1−1)/(902−1) = 0；24 游戏秒内没离开 1 楼 |

`--wall-s` 冒烟：`--minutes 0.2 --wall-s 600` → `render_stats.wall_s = 600.0`。
blarglike 1 分钟局 `wall_capped_s: 24.15`（默认 300s 墙钟只够跑 24 游戏秒，
约 0.09x）——整局必须用 `--wall-s`。

## cavebots：没有干净的 JS 读分器

探针（`/tmp/cavebots_probe.py`，已归档在 `runs/score-reader-fix.md` §5）：
document.title 为空；localStorage 只有一个设置键
`ge_game_cavebots_save`；window 上无任何游戏状态；画面全在 canvas 上。
备选：(1) elapsed_s 代理（battle clock 与局内时间 1:1，须 agent 配合记录
PLAY 时刻 + 终局检测）；(2) 像素读时钟/终局画面；(3) WASM 二进制
transform（极深，不建议）。本批先跑 cavebots 测渲染速度，score 暂记 null（计 0）。

## 整局测量批

`runs/score-reader-batch/`：`run_full_games.py`（四款各跑满整局，断点续跑）、
`aggregate.py`（汇总表）、`README.md`（部署说明，含数据集来源与预计墙钟
约 4–5 小时）。**数据集（`assets/` 22MB，含二进制）不在本 push 里**，部署时
从 Kaggle 官方数据包取；改动文件从本目录覆盖到解压出的 `gga/` 上。
