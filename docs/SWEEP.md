# 补采窗口

一个设备配置列出可编程轮次、可用窗口和各个业务候选的核验门槛。`setup` 读取 `data/sweep-window.json`，注册轮次后检查各补采项是否属于已归档的紧凑版候选。后续读数进入普通 `journal`，只带对应的轮次和码字。门槛属于补采的业务目标，与此时在线索引采用的门槛独立。

## 诊断口径

紧凑索引只保留量化码，原分是 0 至 100 的整数。每个码字按已登记编码契约反解为一个原分区间（端点码夹到 `[0, 100]`）。`preview` 取同一发布、查询、候选且向量指纹与当前候选一致的全部有效读数（旧指纹读数仍留在 `journal` 但不参与诊断），把各读数反解区间取交集：

- 整个区间都不低于门槛（含门槛本身）→ `admit`，可确认准入；
- 整个区间都低于门槛 → `exclude`，可确认排除；
- 区间跨过门槛、没有有效读数、或读数反解区间互不相交（读数矛盾）→ `review`，留待复核。

分批、乱序导入以及同一条读数重送都只写入或重放同一条 journal 记录，不改变诊断；同坐标不同码的重送仍按既有契约拒绝。设备模拟器的 `native_score` 只用于在设备侧生成实际码字，计划与诊断只读已登记读数。

## 档位寄存器与窗口串行

`program` 镜像设备控制面的低层指令。一台设备只有一份共享 profile 寄存器，但每个窗口在 `sweep_run` 中固定自己的轮次：`capture` 一律按**该窗口已编程的轮次**编码，即使寄存器随后被指向下一窗口，也不会改写仍在等待回件的本窗码字（修复串档）。当还有未收尾窗口时，给另一个窗口 `program` 会收到 `device busy`，需先 `finish`/`deliver` 收尾后重试；同一窗口重复编程同一轮次仍是幂等重放。上一窗关闭后，下一窗口才能用新档位实际采集。

`recommend` 为值班入口给出本窗的默认取舍：枚举受支持轮次在当前已登记区间内可达的码字及其对每个门槛的效果，优先选择能让最多目标得到明确结论的轮次，平手时先保 `fast-gate` 上线审核样本、再清 `clean-drain` 复核项。已编程窗口返回 `locked: true` 的实际轮次。输入换成其他读数或门槛时，结论随实际回件变化。

`capture` 是离线验证时使用的设备上报模拟器，原分作为设备模拟输入，只存输出码和候选标识。`finish` 在目标都完成后结束当前窗口。`deliver` 将现有诊断分流：`admit → positive`、`exclude → negative`、`review → deferred`，再由 `export` 读回交付；待复核项始终留在 `deferred`。线上正常索引、容量和结果分页在同一工程里独立使用。

| HTTP POST | JSON 字段 | 说明 |
| --- | --- | --- |
| `/sweep/setup` | `payload` | 登记补采设备配置 |
| `/sweep/preview` | `device` | 各目标的区间诊断、门槛与原始证据读数 |
| `/sweep/recommend` | `device`, `window` | 本窗默认轮次、可达码字效果与锁定状态 |
| `/sweep/program` | `device`, `window`, `profile` | 编程设备轮次；有未收尾窗口时拒绝其他窗口 |
| `/sweep/capture` | `device`, `window`, `target`, `native_score` | 设备模拟，按窗口轮次编码并读回实际码字 |
| `/sweep/status` | `device`, `window` | 已采项目与当前设备寄存器 |
| `/sweep/finish` | `device`, `window` | 收尾，需所有目标有回件 |
| `/sweep/deliver` | `device`, `window` | 提交 positive/negative/deferred 三列交付 |
| `/sweep/export` | `device`, `window` | 读取已经保存的交付 |
