---
name: task-check
description: 按已审项目清单执行本地固定验证，交接可复查的运行编号和计数。
---

先按项目规则核对任务范围、授权和源码。适用于人工、主会话、同端实施员与双向跨端实施。只在已有权限内运行可信项目代码，不能提权、代替实施方确认、验收或独立复审。只读审查员仅查询已有证据，另起验证由允许写仓外记录的一方执行。

在 Git 项目根运行。新任务的原生和跨端 `--brief` 均可按项目规则使用普通 run、result，无需派发号。未选装或无清单时沿用项目原入口并逐项保留证据。配置或记录非法、命令失败、版本变化时须核实原因，不能按已通过处理。

```bash
check=.agents/skills/task-check/scripts/task-check.py
python3 -I -B "$check" list
python3 -I -B "$check" run unit
# 另一终端把 rid 设为上行启动时 stderr 打印的 run= 后 16 位编号
python3 -I -B "$check" status "$rid"
python3 -I -B "$check" result "$rid"
# 确认复审和追溯结束
python3 -I -B "$check" clean "$rid"
```

`list` 只读列出 ID、门禁名、类型与秒数。人工核对配置中的 argv、脚本、依赖和工具路径后才可显式 run 单个 ID。同步等待完成，stdout 只给 JSON。退出 0 表示操作成功，status 可返回 running，此时 result 仍退出 1。失败、超时或过期退出 1，缺配置、错误、忙、无权限或需外部执行退出 2。仅当前源码的 passed 可导出 evidence。详见[配置、回传与边界](./references/contract.md)。

仅使用带锁派发协议的跨端按派发中的固定清单执行 `run ID --dispatch DISPATCH`，仅交回运行编号。冻结的 task-batch v1 按原固定版本协议续做，原生和最终验证使用 `run ID --story STORY --dispatch DISPATCH`，两个编号由当前 task-batch 状态提供。仅原生实施和最终宿主的新派发可接收，不能复用旧 run。外部门禁由各自获授权适配器执行。受限项始终独立授权，详见[派发、影响建议和复用](references/contract.md#派发影响建议和复用)。

原生中间自检去重可用 `reuse ID RUN` 只读核对普通运行。默认限同版，跨版须显式声明封闭 inputs，直接覆盖须经审查的 covers。仅 `status=reusable` 表示指定范围仍适用。保留原编号，不能当作派发回执或最终全量。见[原生检查的只读复用](references/contract.md#原生检查的只读复用)。

正式首审整单同版全量实跑。仅新原生低风险局部返工续审，经项目评审选用并完成影子对照的封闭 test 可用 `review ID RUN` 只读核对单项候选。核实原日志和验收覆盖，疑问全跑。见[低风险返工续审](references/contract.md#低风险返工续审)。
