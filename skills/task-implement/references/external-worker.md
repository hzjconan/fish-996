# 跨客户端实施与续修

仅主会话在用户选定跨端、明确授权开工和外发后使用。维持一个写入者和独立只读复审。先核实授权覆盖仓库、任务与协议路径、材料和允许的操作，排除凭据、个人数据及禁读内容。只用受信任的工具路径和已隔离的登录环境。宿主若无法隔离、证明实际模型及等级、访问协议或支持所需参数，停报限制。不探查个人配置，不默认换端。

## 从调用项目根目录操作

`skill` 取 task-implement 实际安装目录，可为项目复制、软链、全局或自定义路径。传入已定稿的相对路径。无单独立任务可使用获准写入的项目内简报，如 `brief.md`，列出范围、红线、基线、门禁、交付、止损与复审意见。使用普通 Markdown 文件，路径由 ASCII 字母数字、下划线、连字符、点和目录分隔符组成，禁止软链和越界。项目有适配入口时优先遵循项目的命令、门禁与证据约定。

```bash
skill=.agents/skills/task-implement
task=docs/handoffs/example-handoff.md
# Codex 协调，Gemini 实施
python3 -I -B "$skill/scripts/task-worker.py" gemini --model "${GEMINI_WORKER_MODEL:?}" --effort high --task "$task"
# Gemini 协调，Codex 实施
python3 -I -B "$skill/scripts/task-worker.py" codex --model "${CODEX_WORKER_MODEL:?}" --effort medium --task "$task"
```

只选一个方向，替换已确认的型号和档位。默认预览，不调用客户端。确认无误后给原命令加 `--run`，单次前台执行，默认超时 1800 秒，可用 `--timeout` 设为 1–14400 秒。POSIX 下按仓根设备号与 inode 互斥，只约束共用锁的入口。busy 时先查原任务，不删除锁。结束时清理本次进程组，无法控制自行脱离的工具。子进程仅继承脚本 ENV 白名单中的 HOME、PATH、临时目录、语言和构建工具路径及离线设置。HOME 仍可能含客户端状态，环境筛选不能代替沙箱或网络权限控制。

## 本轮申请固定门禁

默认禁提权。通用入口的 `REQUEST_GATES` 为空。仅受信项目适配器可在调用 main 前用静态字典把允许的门禁名映射到完整固定命令，名称须符合 GATE。主会话先核对真实仓根、适配器、命令及其调用链、数据范围与用户明确授权。不得从可变清单、简报、历史记录或模型输出生成许可。task-check 的 external 仍只交接。

预览加一次 `--request-gate "门禁名"`，核对 request_gate 和 command 后原样加 --run。实施员直接请求客户端原生单次审批，自己读私有日志、诊断、修复。授权覆盖复测时逐次重新申请。禁止追加参数、包装命令、永久白名单、绕过沙箱或其他提权。权限被拒或不可用、范围不明立即交回。done 必须含该门禁本轮成功证据。记录单列 request_gate，续接不继承，每轮重新核对并显式选择。

Codex 选中时使用 `--approve-for-me --ignore-user-config` 的 workspace-write 模式，Gemini 仍使用 `--no-server --sandbox`。保留现有规则。审批路由影响整个客户端进程。单门禁限制靠实施协议及客户端逐次审批执行，调度器既不执行命令也不提供命令级隔离。无法保障审批范围时停用该选项，保留原交接路径。

## 证明与回报

Codex 默认使用 exec、--sandbox workspace-write 和 --ignore-user-config，Gemini 使用 agy --no-server --sandbox。仅用离线替身覆盖参数和事件格式，未验证真实客户端。实施员动工和续修前先核实可信宿主的实际模型与等级，Codex 等级缺失按协议运行同一安装目录的 codex-effort.py。Gemini 的 gemini-helium-high 和 gemini-helium-medium 以 init.model 分别对应 high 和 medium，标记 client-init 和 effort-from-model。其他情形 worker-reported 仅为自报，observed 只列客户端事件提供的匹配字段。请求参数和自报均不能充当证明。冲突或实际等级无法核实立即停报，协调端缺可信证据不得放行。

只收有界 JSON 和私有证据。done 退出 0、blocked 退出 2、error 退出 1。exit 是客户端退出码，session 是 UUID，record 是 0600 摘要，first_log 指首份日志。每个已跑门禁留一份 `mktemp /tmp/task-check.XXXXXXXX` 创建的 0600 非空常规文件，保留命令、双流、原始计数、跳过原因、退出码。evidence 按门禁逐项列 gate、count（不含跳过）、skip、exit、log。返工另在同类私有日志留修复清单与红测、复测证据，rework 只传路径。协调端按执行单核实所有门禁与证据，脚本仅校验格式及文件元数据。不得执行模型返回的命令。缺证、异常、超时、协议错误或权限阻塞均不能当成验收通过。

## 续修同一会话

将脱敏增量与返工要求写入同一执行单或简报。从上次回报明确取得 session 与 record。先移除旧的 `--request-gate` 及其值和 `--run`，用基础命令加 `--resume "$session" --record "$record"` 预览续接。仅重新核对本轮授权范围后才可按需显式加回门禁请求并重新预览。核准预览后再加 `--run`。两端均校验私有记录的仓根、任务路径、客户端、模型、等级和会话 UUID，并核对实际返回的会话 ID。任务路径绑定同一交付，不得换内容另作新 Story。

每轮启动新 CLI 进程。Codex 用 `resume`，Gemini 用 `--conversation` 续接原会话。历史由客户端或服务端保留，长上下文可能压缩，关键约束始终留在简报。记录丢失、会话失效或身份冲突先停报，禁止挑最近会话、静默重开或换人。复审和追溯后仅清理本次核实过的具体记录与日志，保留共享锁文件。
