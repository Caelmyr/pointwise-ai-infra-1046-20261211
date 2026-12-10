# 输入及接口规范

## 打包方式

`data/maintenance.json` 同时描述首次装载的资源池、租户、检索门槛、索引归档、采集轮次和遥测记录。`load` 会将整个包写入同一个本地数据库。默认数据库是 `.roundkey/index.db`。文件可以通过 `load FILE` 指定。`ingest FILE` 接受同样结构的独立采集记录数组。

- `tenant` 是租户代号。标识符采用 1 至 64 个 ASCII 字母、数字、点、下划线和短横线，首字符必须是字母或数字。
- `pool` 是常驻容量块数。每个已激活索引扣除其 `blocks`，其他租户的 `reserve` 也占用池容量。每个租户同时对应一份常驻索引，新查询由它处理。发布前的索引文件可以存在 SQLite 归档里。
- `floor` 是整数准入门槛，含门槛本身。原生整数分的范围是 0 至 100，门槛也在该范围。
- `releases` 第一项用于租户首次装载。每个版本有 `name`、`mode`、`blocks` 和 `queries`。`queries` 把查询名映射到候选列表，每条候选带 `item` 和 `vector`，原生索引另外带 `score`。`vector` 标识候选实际被打分的向量。相同版本名只能重放相同内容。
- `books` 的轮次记录包含 `round`、`width`、`shift` 和 `max_code`。采集器使用 `codebook/encoding.py` 中的正向编码规则，端点码覆盖取值夹到端点的情况。登记后同名轮次的参数固定。
- `readings` 每条形如 `[release, query, item, vector, round, code]`，也支持以这些字段为键的对象。采集端可以补发历史指纹的存量遥测，`journal` 会列出。五元坐标相同而码值不同的重放会被拒绝。合法读数可分批导入，同一读数只登记一次。

## HTTP

`GET /healthz` 返回本地数据库服务状态。`GET /routes` 提供完整路由。以下业务入口使用 POST 和 JSON 对象。

| 路径 | 请求字段 | 当前入口 |
| --- | --- | --- |
| `/preview` | `tenant`, `release`, `query` | 在当前租户门槛下预览给定归档版本 |
| `/activate` | `tenant`, `release` | 执行低层常驻切换并检查池容量 |
| `/reserve` | `tenant`, `blocks` | 为尚未加载索引的租户预留容量 |
| `/floor` | `tenant`, `floor` | 更新当前方案的门槛修订号 |
| `/status` | `tenant` | 查看当前的索引、门槛和池容量 |
| `/search` | `tenant`, `query`, 可选 `size` | 打开查询并取第一页 |
| `/resume` | `tenant`, `query`, `cursor` | 继续既有查询 |
| `/close` | `tenant`, `query`, `cursor` | 关闭一次结果查询 |
| `/ingest` | `readings` | 登记一批采集记录 |
| `/sessions` | `tenant`, `query` | 查看有活动游标的位置统计 |

检索结果按 `item` 稳定排序。每页最多 50 条。响应里的 `view` 给出发布版本、修订号、阈值和容量。`cursor` 为下一页凭据，空值表示到达末页。`offset` 为本页在结果中的偏移。游标绑定租户和查询，自首次打开起有效一小时，返回到期时间的单位是 Unix 秒。
