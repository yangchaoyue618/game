# Smart Buildings sweep — 魔搭 CPU 实例运行手册（给总台，浏览器终端用）

> 包已备好：`smart-buildings-sweep.tar.gz`（远程存储链接见总台消息；本地同款在
> `~/workspace/goals/make-fun-usdc/hidden_files/kaggle/smart-buildings/`）。
> 包里是断点续跑快照：**34/150 已完成**（只含各对的 `summary.json`，34 个；
> 每对的图和时间序列 CSV 共 390MB 故意没打进去，续跑用不着）。
> 实例：魔搭 CPU 8 核 / 32GB，单次剩余约 7 小时；sweep 是纯 CPU（numba + numpy，
> 不装 torch、无 GPU 代码，本机 CPU 虚拟机已跑 20 小时），8 核预计约 20 对/小时，
> 剩 116 对约 5–6 小时，单次时限内能跑完；万一会话先断，`/mnt/workspace/` 是持久化
> 目录，结果都在，下次开机从同一断点续跑。

## 0. 先确认 Python 版本（必须 >= 3.12，pyproject 硬要求）

```bash
cd /mnt/workspace
python3 --version
```

- 若显示 3.12.x，直接走下面第 1 步。
- 若低于 3.12，先建一个 3.12 环境（约 2–3 分钟），后面所有命令里的 `python3` 改成
  `conda run -n sb312 python`（venv 那步也一样）：
  ```bash
  conda create -n sb312 python=3.12 -y
  ```

## 1. 下载并解包（约 1–2 分钟）

```bash
cd /mnt/workspace
curl -L -o smart-buildings-sweep.tar.gz "<远程存储链接>"
tar xzf smart-buildings-sweep.tar.gz
cd sweep
ls   # 应看到 starter-kit/、run_sweep_batched.py、run_baseline_sweep.log、SETUP.md
```

## 2. 重建 venv（约 3–5 分钟；venv 带绝对路径，跨机器复制会坏，必须重建）

```bash
cd /mnt/workspace/sweep/starter-kit
python3 -m venv .venv
.venv/bin/pip install -e .   # 按 pyproject 装全部依赖；若 PyPI 慢，加 -i https://pypi.tuna.tsinghua.edu.cn/simple
.venv/bin/python -c "import numpy, numba; print(numpy.__version__, numba.__version__)"
# 期望输出：2.0.2 0.60.0（numba 0.60 只支持 numpy <= 2.0，版本错了会导入即坏）
```

## 3. 冒烟：一对（约 6–15 分钟，也是正式要跑的对，不浪费）

```bash
cd /mnt/workspace/sweep
python3 -u run_sweep_batched.py --pairs building_train_2/denver_8/pid_water
# 看到 DONE ... in X.Xm 且 summary.json 的 total_steps==8640 才算通
python3 -c "import json; d=json.load(open('starter-kit/smart_buildings/results/building_train_2/denver_8/pid_water/summary.json')); print(d['total_steps'], d['avg_reward'])"
```

## 4. 正式开跑（nohup 后台，8 核用 5 个并行，留 3 核给系统）

```bash
cd /mnt/workspace/sweep
setsid nohup python3 -u run_sweep_batched.py --max-pairs 0 --workers 5 >> sweep_modelscope.log 2>&1 < /dev/null &
sleep 150
ps -ef | grep "[r]un_sweep_batched.py"   # 应看到进程在，父进程为 1
tail -5 sweep_modelscope.log
```

`--max-pairs 0` = 不限对数一直跑完；队列按 transfer、pid_water、pid 优先排，
决策相关的均值先收敛。每对跑完立即写 `summary.json`，实例断了也不丢已完成的对。

## 5. 查进度（每小时看一眼）

```bash
cd /mnt/workspace/sweep
python3 -c "import json,glob; print(sum(1 for p in glob.glob('starter-kit/smart_buildings/results/*/*/*/summary.json') if json.load(open(p)).get('total_steps')==8640), '/150')"
tail -3 sweep_modelscope.log
```

150/150 后，在实例上算 5 策略均值（与本地同一段脚本，avg_reward 按场景平均），
报总台；再把 `starter-kit/smart_buildings/results/` 同步回本机工作区即可。

## 注意

- **同一时间只许一个 runner 在跑**：本地看门狗已暂停，本地在途的一批（最多 5 对）
  跑完或死掉即停，不会再开新批；魔搭这边是唯一 runner。
- 本地那批若在打包后又跑完一两对，魔搭这边会重跑那一两对（模拟器确定性，结果逐位
  一致，纯属少量重复，不影响均值）。
- 日志出现 FAIL / Traceback 立即停下看，不要让它空转烧实例时长。
- CPU 实例时长长期有效，不用省；但单次会话剩约 7 小时，跑完 150 对约 5–6 小时，
  时间够，中间别让它空转超过 1 小时（会自动关）。
