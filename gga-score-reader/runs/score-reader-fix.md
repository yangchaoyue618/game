# Score reader 修复 — 原因、改动、验证

## 1. 原因：本地 kit 根本没有 reader（不是接线断了）

本地 episode.json / steps.jsonl 里 `score`、`raw_best`、`state` 全是 null，根因是
`gga/readers/__init__.py` 的 `READERS` 是空字典——读分器被官方从参赛者数据包里扣下了，
本地 kit 从来就没有它们。接线（gateway /stop → runner → episode.json）本身是通的，
只是上游永远返回 None。

证据链（行号以当前工作区为准）：

1. `gga/readers/__init__.py:7` — `READERS: dict = {}`。文件头 docstring 明说：
   “Score readers, withheld from the participant dataset. The real package enumerates
   every game id, including held-out ones, so it is not shipped here. A game with no
   reader is simply unscored … Scoring happens in the gateway container, which
   receives the full package.”
2. `gga/game.py:138` — `self.reader = READERS.get(game_id)`，对所有游戏都是 `None`。
3. `gga/game.py:650-651` — `get_score()` 开头 `if not self.reader: return None`，
   直接返回，`self.reading`（game.py:181）永远不被赋值。
4. `gga/game.py:723-733`（`_sample`，每 1 秒）— `self._browser.peek()` 在没有
   OBSERVER_JS 的页面上读到 `null` → `validate()` 判 `unavailable`；
   `_merge()` 里 `metric_valid` 为 False，`self._best`（game.py:150）永远是 None。
5. `gga/game.py:859-869`（`stop()`）— `self._final = self.get_score()` 得 None；
   兜底分支 `elif self._final is None and self._best is not None` 也不成立
   （`_best` 是 None），`_final` 保持 None。
6. `gga/gateway.py:121-126`（POST /stop）— `score = game.get_score()` 为 None；
   `raw_best` 按 `None if score is None else game.best_value` 得 None；
   `reading: game.reading` 为 None。/stop 本身返回 `ok: True`，所以 runner
   不报 `stop_error`。
7. `gga/runner.py` `run_episode` 的 finally（约 355-360 行）—
   `meta.update({k: stopped.get(k) for k in ("score", "raw_best", "elapsed_s",
   "video", "video_start_s", "reading")})`，把三项 null 原样写进 episode.json。
8. steps.jsonl 同源：`_play` 每步记的 score/state/value 取自同一条
   get_score/reading 路径，故每步都是 null。
9. `gga/scoring.py` 本身没坏：`summarize_run` 用 `meta.get("raw_best")` 重算，
   为 None 时退到 `meta.get("score")`，也是 None → 该局计 0 分（与榜单规则一致）。
   所以缺的只是 reader，计分模块不用动。

实测复核（5 份 episode.json，全是 `status: "ok"`，三项全 null）：

| 局 | status | elapsed_s | steps | score / raw_best / reading |
|---|---|---|---|---|
| runs/20261127_014913_submission_agent/off_line | ok | 600.0 | 2998 | null / null / null |
| runs/20261127_014708_submission_agent/off_line | ok | 60.0 | 299 | null / null / null |
| runs/20261127_020454_submission_agent/asteroid_capitalist | ok | 8.75 | 32 | null / null / null |
| runs/20261127_020011_submission_agent/blarglike | ok | 17.3 | 19 | null / null / null |
| runs/20261127_020938_submission_agent/cavebots | ok | 7.35 | 12 | null / null / null |

另：steps.jsonl 逐行核对（off_line 10 分钟局第 1 步与第 2998 步）：
`score: null, state: null, value: null`，全程无一非空读数。

SETUP.md:88、181 早已写明这是设计如此：“score=None（本地无 score reader，属正常，
不是失败）”、“本地无 score reader，分读终帧画面”。

结论：不是 reader 没接、不是 runner 走了另一条路——是本地根本没有 reader。
修复 = 按 `gga/state.py` 的 Reader 机制，给四款样例游戏各写一个读分器
（读游戏自身的 JS 状态，绝不读像素），让 `get_score()` / `best_value` /
`reading.state` 真正产出读数；接线不动。

## 2. 修复设计（每款的读分来源）

读分器机制（`gga/state.py`）：Hook 用 sha256 钉住 bundle 文件，`replace` 锚点
（锚点在原文中必须恰好出现一次）或 `append` 追加 JS，使页面暴露
`globalThis.__ggaGroundTruthRead()`，返回 `{state, value, details?}`；
`OBSERVER_JS` 每动画帧轮询并保留 run 最佳值；`validate()` 规范化。
state 取值：loading / menu / setup / playing / terminal / unavailable；
非 playing/terminal 的 value 强制为 0 且不计分。

| 游戏 | 引擎 | 读分来源（游戏自身状态，非像素） | value 口径 | state 判定 |
|---|---|---|---|---|
| off_line | 原生 JS（Ga） | `script.js` 全局 `score`，显示分 = `Math.floor(score/10)`；`highScore` 为 localStorage 持久最高分（每局新浏览器上下文从 0 起） | `Math.floor(score/10)`，与诊断 §2 的 42 分 → 0.054（42/781）一致 | `gameScene.visible` → playing；`g.state === end` → terminal；其余 startScene 可见 → menu |
| asteroid_capitalist | Phaser 3（webpack） | `app.js` 模块内 `var x={score:0}`（唯一出现一次），击杀事件 `SCOREAWARDED` 时 `x.score += t`，HUD 文本 `"$ "+T()`；`x.world` 在局内存在、GAME.ENDED 后置 `void 0` | `x.score`（dollars 原值） | `x.world` 存在 → playing；曾经存在后消失 → terminal（闭包内 latch）；否则 menu |
| blarglike | GameMaker HTML5 | 全局 `global.gmlplayer_score`，由 `gml_Script_scr_update_player_score` 维护：`floor × nutrients`（与游戏说明一致）；另有 `global.gmlplayer_floor`、`global.gmlplayer_nutrients`、`global.gmlplayer_health`、`global.gmlhigh_score` | `global.gmlplayer_score` | `g_pBuiltIn.room === room_first`（title 房）→ menu；`global.gmlplayer_health === 0` → terminal；其余 → playing |
| cavebots | Go + Ebiten（WASM） | 待定：见 §5。wasm 符号已 strip（只剩 `main.main`）；游戏有 localStorage 存取（"load game data with key %q"）、"Defeat!"/"Victory!"/"Timer expired" 终局状态；games.json 备注：battle clock 与局内时间 1:1，PLAY 点击后从 0.65s 起计，满 600s 或打掉 mutant base 读 600 | survival_seconds（battle clock 秒数） | 待定 |

另需补 `gga/readers/pause.py`（`browser.py:647-648` 在有 reader 时 import
`pause_input_script` / `without_pause`；本地此前从未走到这行）：
两者按接口做无操作实现——`without_pause(reader)` 原样返回 reader，
`pause_input_script(game_id)` 返回空串（browser.py:744-745 只在非空时注入）。

bundle 文件 sha256（修复时钉住）：
- `Racing/off-line/web_build/src/js/script.js` — `9a5bdb2e…82cce30`
- `Action/asteroid-capitalist/web_build/dist/app.js` — `9e2953a5…57fefb`
- `Adventure/blarglike/web_build/html5game/Blarglike.js` — `99b7a2a6…bd15a17`
- `Strategy/cavebots/web_build/main.wasm` — `f4b41f48…7243d21c`
- `Strategy/cavebots/web_build/wasm_exec.js` — `7efa2b8f…63ddf0d2`
- `Strategy/cavebots/web_build/index.html` — `7988bc7e…90fc46045d0f520`

## 3. 改动（2026-11-30）

只动 harness（`gga/` 与 `runs/` 下的脚本/文档），接线与计分模块一字未动。

**新增 `gga/readers/__init__.py`**（三款 Reader；cavebots 未注册，见 §5）：
- off_line：`Hook(path="Racing/off-line/web_build/src/js/script.js",
  sha256="9a5bdb2e…82cce30", append=…)`——经典脚本末尾追加，与游戏全局同作用域；
  读 `Math.floor(score/10)`；`gameScene.visible` → playing，`g.state === end` →
  terminal，其余 → menu。
- asteroid_capitalist：`Hook(path="Action/asteroid-capitalist/web_build/dist/app.js",
  sha256="9e2953a5…57fefb", replace=(("var x={score:0};", <定义>),))`——锚点在原文中
  恰好出现一次，在模块作用域内定义 reader（闭包捕获 `x`）；读 `x.score`；
  `x.world` 存在 → playing，曾存在后消失 → terminal（闭包 latch），否则 menu。
  初版因 Python 转义写错出过 SyntaxError，已改成单引号 Python 字符串修好。
- blarglike：`Hook(path="Adventure/blarglike/web_build/html5game/Blarglike.js",
  sha256="99b7a2a6…bd15a17", append=…)`——读 `global.gmlplayer_score`；
  `health === 0` → terminal，`room === room_first` → menu，其余 → playing。
- `instrument()` 实测三款全部通过（reader 符号在打补丁后的字节里）。

**新增 `gga/readers/pause.py`**：`without_pause(reader)` 原样返回 reader；
`pause_input_script(game_id)` 返回空串（browser.py:744-745 只在非空时注入）——
本地 reader 直接采样页面现状，不需要暂停游戏。

**`gga/runner.py` —— `--wall-s` 贯通**（整局长跑必需；默认 allowance = 预算 600s +
WALL_SLACK_S 240s = 840s 墙钟，慢速游戏在 840s 内只能跑约 100 游戏秒就被
wall-capped，见 §4 blarglike 的 `wall_capped_s: 24.15`）：
- `run_episode(..., wall_s=None)` → `_launch_gateway(game_id, port, minutes, out, wall_s)`；
- `run_game(..., wall_s=None)` 透传；`main` 加 `--wall-s` CLI 参数。
- gateway 侧本来就有接口：`gateway.py:48 create_app(..., wall_s)` → `config["wall_s"]`
  → `game.py:238 initialize`；runner 只是把这条线从 CLI 接通。

**未动的**：`runs/v0-submit/agent.py`（冻结副本，sha256 仍为 `1f7f5d1b…`）、
`submission/agent.py`（v0.1 线的策略逻辑）、`gga/scoring.py`（计分没坏）、
`gga/game.py` 与 `gga/gateway.py` 的 /stop 逻辑（除 wall_s 透传外无改动）。
`score` / `raw_best` / `state` 进 episode.json 的路径就是原来那条（§1 第 7 步），
现在上游终于不再是 None。

## 4. 本地验证（2026-11-30，冻结 v0 agent，1 分钟短局）

| 局 | status | steps | score | raw_best | reading | states |
|---|---|---|---|---|---|---|
| off_line 1min | ok | 299 | 0.02177 (= 17/781) | 17 | playing, value 14, best 17 | playing 54.9s, terminal 4.0s（死过一次） |
| asteroid_capitalist 1min | ok | 188 | 0.07465 (= 430/5760) | 430 | playing, value 430, best 430 | menu, playing |
| blarglike 1min | ok | 30 | 0.0 | 1 | playing, value 1, best 1 | menu, playing |

命令（以 off_line 为例）：
`xvfb-run -a .venv/bin/python -m gga.runner --game off_line --minutes 1 --agent runs/v0-submit/agent.py --out runs/score-reader-verify-1min`

核对要点：
- off_line：raw_best 17 = steps.jsonl 最大值 17 = render_stats best_by_minute [17]；
  steps 有值 60/299（末步 score/state/value 为 None 是采样间隙，正常）；
  `gga.scoring --run` 打印 off_line 0.022、first>0 在 1s、4 款均值 0.0054（其余 3 款未跑计 0）。
- asteroid：raw_best 430 = steps 最大值 430；observer_failures 为 None。
- blarglike：score 0.0 是**正确的**，不是 reader 失效——raw_best 1 = floor 1
  （开局 floor=1 × nutrients=1），归一化 (1−1)/(902−1) = 0；24.15 游戏秒内 agent
  没离开过 1 楼。`wall_capped_s: 24.15`：默认 300s 墙钟只够跑 24 游戏秒（约 0.09x），
  这正是整局必须用 `--wall-s` 的原因。
- `--wall-s` 冒烟：`--game off_line --minutes 0.2 --wall-s 600` → episode.json
  `render_stats.wall_s = 600.0`，score 0.02177、raw_best 17（与 1 分钟局一致：
  agent 在前 12 游戏秒内已拿到 17 分后死亡）。

## 5. cavebots 读分器（2026-11-30 探针结论：没有干净的 JS 信号）

探针 `/tmp/cavebots_probe.py`：Game 类直接驱动，点 PLAY（800,350），15s 与 30s 后
各 dump 一次 document.title、localStorage、window 上匹配
score|timer|time|health|game|state|battle|surviv|clock|ebiten|go 的全局名、
canvas 数、body 文本。两次 dump 结论一致：

- document.title：空字符串。
- localStorage：只有一个键 `ge_game_cavebots_save` =
  `{"SoundLevel":2,"MusicLevel":2,"Difficulty":0,"FirstTime":false}`——纯设置，
  无分数、无存活时间、无局状态。
- window 匹配到的全局名全是浏览器内置（VisibilityStateEntry、Gamepad*、
  TimelineTrigger* 等）加一个 `Go`——那是 wasm_exec.js 的 Go 运行时命名空间，
  不是游戏状态。
- canvas 1 个，bodyText 空——画面全在 canvas 上，DOM 里什么都没有。
- 附带实测：cavebots 本地约 0.33x（15s 墙钟 → 4.9 游戏秒；45s 墙钟 → 14.9 游戏秒），
  比诊断估计的 0.06–0.13x 快；`get_score` / `best_value` 全程 None（意料之中，
  无 reader 可注册）。

结论：**cavebots 没有 ground-truth JS 读分器**。备选（按推荐度排序，本任务不做）：
1. **elapsed_s 代理**：battle clock 与局内时间 1:1，PLAY 点击后从 0.65s 起计——
   若 agent 记录 PLAY 点击时的 elapsed_s、runner 检测到终局（或局结束），
   存活 ≈ 终局 elapsed_s − PLAY elapsed_s。须 agent 配合 + 终局检测，属 v0.2+ 工作。
2. **像素读时钟/终局画面**：canvas 上画着时钟与 "Defeat!"/"Victory!"/"Timer expired"，
   可 OCR/像素匹配读出——但那是感知层读数，不是 ground truth，须另设计 reader 接口。
3. **WASM 二进制 transform**：符号已 strip，只剩 `main.main`；在 14MB wasm 里找
   时钟变量并导出，极深且脆弱，**不建议**。

本批处理：cavebots 照常进整局测量批（测渲染速度与 agent 行为），score 暂记 null
（聚合时计 0，见 §6）；等上面任一方案落地再重测这一款。

## 6. 整局测量批（脚本已备好，未在本地启动）

位置：`runs/score-reader-batch/`——
`run_full_games.py`（四款各跑满整局）+ `aggregate.py`（汇总表）+
`README.md`（部署说明）。

- 用法（魔搭 CPU 实例上，gga/ 目录内）：
  `xvfb-run -a .venv/bin/python runs/score-reader-batch/run_full_games.py --out runs/full-games-v0`
  随后 `.venv/bin/python runs/score-reader-batch/aggregate.py --run runs/full-games-v0`。
- 断点续跑：某款的 `<out>/<game>/episode.json` 已存在且 status ok、score 非 null
  即跳过；杀进程最多丢在途一局（runner 自身 teardown 仍会写该局 episode.json）。
- 每款 `--wall-s`（上限，不是目标；跑得快就提前结束）：off_line 1200、
  asteroid_capitalist 10800、blarglike 10800、cavebots 7200。
- 本地实测渲染速度（4 核）：off_line 0.99x、asteroid ~0.15x、blarglike 0.089x、
  cavebots 0.33x（空闲，战斗时可能更慢）。魔搭 8 核实例应更快。
- 预计墙钟（魔搭，顺序跑，最坏按本地速度算）：off_line ~10–12 分钟、
  asteroid ~70–110 分钟、blarglike ~110–170 分钟、cavebots ~30–60 分钟；
  **合计约 4–5 小时**。cavebots 的 score 在 reader 落地前为 null（计 0）。
- 聚合脚本已用 1 分钟验证局实测过：off_line 0.0218、4 款均值 0.0054，
  与 `gga.scoring --run` 一致。
- GitHub：见 `README.md`（push 结果与实例部署步骤）。
