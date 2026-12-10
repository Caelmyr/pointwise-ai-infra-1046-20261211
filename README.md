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
python3 -m roundkey sweep program collector-1 night-01 probe75
python3 -m roundkey sweep capture collector-1 night-01 fast-gate 76
python3 -m roundkey sweep capture collector-1 night-01 clean-drain 76
python3 -m roundkey sweep finish collector-1 night-01
python3 -m roundkey sweep deliver collector-1 night-01
python3 -m roundkey sweep export collector-1 night-01
```

`capture` 是向设备模拟器提供源数据的命令。末项为模拟的设备侧原分。参见 [补采接口规范](docs/SWEEP.md)。

## Optional Docker Compose

```bash
docker compose up --build
```

容器通过 `21360` 提供同一 HTTP 服务。命名卷保存 SQLite 文件。
