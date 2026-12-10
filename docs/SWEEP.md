# 补采窗口

一个设备配置列出可编程轮次、可用窗口和各个业务候选的核验门槛。`setup` 读取 `data/sweep-window.json`，注册轮次后检查各补采项是否属于已归档的紧凑版候选。后续读数进入普通 `journal`，只带对应的轮次和码字。门槛属于补采的业务目标，与此时在线索引采用的门槛独立。

`program` 镜像设备控制面的低层指令。一个采集设备的编码器使用一份共享 profile 寄存器，修改会改变随后的采集。`capture` 是离线验证时使用的设备上报模拟器，原分作为设备模拟输入，只存输出码和候选标识。`finish` 在目标都完成后结束当前窗口。`deliver` 将现有诊断分流为 `positive`、`negative`、`deferred` 三列，再由 `export` 读回交付。线上正常索引、容量和结果分页在同一工程里独立使用。

| HTTP POST | JSON 字段 | 说明 |
| --- | --- | --- |
| `/sweep/setup` | `payload` | 登记补采设备配置 |
| `/sweep/preview` | `device` | 当前各目标的门槛报告 |
| `/sweep/program` | `device`, `window`, `profile` | 编程设备轮次 |
| `/sweep/capture` | `device`, `window`, `target`, `native_score` | 设备模拟，读回实际码字与轮次 |
| `/sweep/status` | `device`, `window` | 已采项目与当前设备寄存器 |
| `/sweep/finish` | `device`, `window` | 收尾，需所有目标有回件 |
| `/sweep/deliver` | `device`, `window` | 提交三列交付 |
| `/sweep/export` | `device`, `window` | 读取已经保存的交付 |
