# Roundkey · 向量索引检索网关

## Local Python 3.11

在工程根目录运行。仅需 Python 标准库，演示和探测使用临时数据库。

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 -m roundkey demo
PYTHONPATH=src python3 -m roundkey bench --runs 200
PYTHONPATH=src python3 -m roundkey fuzz --seed 1533 --trials 20
```

`demo` 装载同一租户的两个索引版本，预览紧凑版，读取当前原生结果并在打开数据库后继续取页，最后对低门槛的小查询执行紧凑版检索。`bench` 报告预览的吞吐、p95 延迟和跟踪到的 Python 堆峰值。`fuzz` 对拍采集重放、阈值扫描和单次评估。

## 轮换演练

以下命令共用一个 SQLite 数据库。`load` 可以重复执行，重放只补入从未登记的记录。

```bash
export PYTHONPATH=src
python3 -m roundkey --db .roundkey/index.db load
python3 -m roundkey --db .roundkey/index.db status semantic
python3 -m roundkey --db .roundkey/index.db inspect coverage micro-b
python3 -m roundkey --db .roundkey/index.db preview semantic micro-b q-route
python3 -m roundkey --db .roundkey/index.db search semantic q-route --size 1
```

用上一条响应的 `cursor` 执行 `python3 -m roundkey resume semantic q-route "$CURSOR"`。执行 `python3 -m roundkey --help` 可查看当前命令。按 [输入及接口规范](docs/SPEC.md) 查看采集记录的字段、分页响应和 HTTP 路由，按 [工程说明](docs/DESIGN.md) 查看状态的持久化位置。

```bash
PYTHONPATH=src python3 -m roundkey serve --port 21360
curl http://127.0.0.1:21360/healthz
```

## 补采窗口

```bash
export PYTHONPATH=src
python3 -m roundkey load
python3 -m roundkey sweep setup data/sweep-window.json
python3 -m roundkey sweep preview collector-1
python3 -m roundkey sweep recommend collector-1 night-01
python3 -m roundkey sweep program collector-1 night-01 probe75
python3 -m roundkey sweep capture collector-1 night-01 fast-gate 76
python3 -m roundkey sweep capture collector-1 night-01 clean-drain 76
python3 -m roundkey sweep finish collector-1 night-01
python3 -m roundkey sweep deliver collector-1 night-01
python3 -m roundkey sweep export collector-1 night-01
```

`capture` 是向设备模拟器提供源数据的命令。末项为模拟的设备侧原分，只用于生成实际码字；诊断与计划只读 `journal` 里已登记的读数。参见 [补采接口规范](docs/SWEEP.md)。

常用入口（CLI 与 HTTP 共用同一套服务规则）：

- `sweep preview DEVICE`：对每个目标用编码契约反解全部有效读数（同一发布/查询/候选且向量指纹为当前指纹），给出原分可能区间和 `admit` / `exclude` / `review`。跨门槛、无有效读数或读数矛盾时为 `review`。
- `sweep recommend DEVICE WINDOW`：为本窗选一个受支持轮次（本配置默认选 `probe75`，先让 `fast-gate` 在门槛 75 上得到明确结论；`clean-drain` 门槛 78 无法被同一轮次结清，留在 `deferred`）。已编程窗口回显锁定轮次；换其他读数或门槛后结论随之变化。
- `sweep program DEVICE WINDOW PROFILE`：编程窗口轮次。仍有未收尾窗口时，对其他窗口的请求返回 `device busy`，收尾后可重试；同一窗口同轮次重复请求幂等。
- `sweep capture ...`：始终按**窗口自身**轮次编码，共享寄存器指向其他窗口也不会串档。
- `sweep deliver` / `sweep export`：把 `admit`、`exclude`、`review` 分别交付到 `positive`、`negative`、`deferred` 并可重新读回。
- HTTP 对应路由为 `/sweep/preview`、`/sweep/recommend`、`/sweep/program`、`/sweep/capture`、`/sweep/status`、`/sweep/finish`、`/sweep/deliver`、`/sweep/export`。

两档独立验证（含重启与跨窗口）：`night-01` 用 `probe75` 先采 `fast-gate` 源分 76；在它仍等回件时提交 `night-02` 的 `probe78` 请求会被拒绝；服务重启后补送 `night-01` 的 `clean-drain` 源分 76，两个回件仍是 `probe75` 的码 7；收尾后 `night-02` 才能用 `probe78` 实际采集（同源分编码为 6）。复跑测试：

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## Optional Docker Compose

```bash
docker compose up --build
```

容器通过 `21360` 提供同一 HTTP 服务。命名卷保存 SQLite 文件。
