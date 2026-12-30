# 旧版跨客户端实施与续修

本页仅适用于既有绑定。新交付按[当前跨端入口](./external-worker.md)执行。文内“新版”均指原有带派发编号的 `--checks` 协议。冻结 v1 任务依照[旧版适用边界](./batches.md#批次计划-v1)，使用任务原固定版本的工具、完整协议文档和记录。单批若有 task-case 条件，跨端必须使用原带编号路径。

仅主会话在用户选定跨端、明确授权开工和外发后使用。维持一个写入者和独立只读复审。先核实授权覆盖仓库、任务与协议路径、材料和允许的操作，排除凭据、个人数据及禁读内容。只用受信任的工具路径和已隔离的登录环境。宿主若无法隔离、证明实际模型及等级、访问协议或支持所需参数，停报限制。不探查个人配置，不默认换端。

## 多批执行单

普通单批维持旧命令。检测到批次声明须用同版本的 task-batch、task-loop、task-worker 与 task-check，不能退回旧入口。开工和外发分别核实。旧调度器自身不具备防降级检查。

1. 按原固定版本的批次协议完成 start、strategy、next。目标 channel 为 external。用返回的 story、batch 和当前 revision，加原有 client、型号、等级、任务和完整门禁预览。仅预览不传 --allow-send，不启动、不产生派发副作用。核对依赖版本、当批范围、通道、门禁和额外权限。自动条件对应的外部映射必须是 test，普通无标记的 check 仍可用。external 展示需宿主处理的全部 ID，host_only 列其中仅允许手动执行的本地项。缺少固定映射或相互矛盾时不得派发。示意命令中的变量均来自本轮已核实的宿主输入。

```bash
args=("$client" --task "$task" --model "$model" --effort "$effort" --checks "$checks"
      --story "$story" --batch "$batch" --revision "$revision")
python3 -I -B "$skill/scripts/task-worker.py" "${args[@]}"
# 仅实际获准时另选 --run 或 --start
python3 -I -B "$skill/scripts/task-worker.py" "${args[@]}" --allow-send --run
```

2. --allow-send 只是宿主对本次授权的确认，不能代替用户授权。实际写入前按仓锁复核预留号、源码和策略。首次不能带续接参数。worker 绑定原派发并返回更新的 revision。--start 用原 dispatch 执行 wait 或 cancel。长任务抢锁返回 busy，不重派。等后台退出后再处理迟到的控制请求。运行锁绑定设备与 inode，丢失或替换时不得确认取消或接受成功，需核实真实进程。取消和终态写入互斥，取消已被接受时不得以成功交回。外部派发号及终态记录不得重建或改写，异常中断、丢失或无法核实先停报。
3. 核对真实客户端事件和 result，按最新状态令牌用 apply 提交 `{"op":"collect","dispatch":"本次派发号","summary":null}`。仅 done 要把 null 换成核实过的结构化摘要。终态记录封存后不可覆盖。reported 仍待核验，不可直接送审。核验不通过用 return。宿主如在派发后修改暂停策略，应沿用新 revision，不能用旧 worker 回执覆盖新状态。
4. needs_host_check 先 collect，按本轮审批运行固定 host 命令。在接受宿主交回时冻结父派发和签发索引。子派发 result、wait、verify 以及作为最终宿主来源时均需核实原始归属。旧 run 仅用于追溯，最终证据必须重新运行。每个派发单独保存 .issued 签发索引并逐项核对 .host-* 的身份和内容，不完整或不一致停报。按实际执行逐个交回所有宿主 run，成功与失败均不可漏项。busy 和 host-environment 均未启动，不计且不消耗门禁占位。不得继承单次审批。补齐工具或环境后重新核权，仍在原号上执行。retry 与实际交回共用宿主结果校验，核对时间、源码、来源、有效门禁类型、非空环境及封存证据。实际交回还会用当前可信适配器复核静态映射。请求的 blocked_gate 尚未执行或缺少完整回执时，retry 拒绝且保留原派发。仅其他门禁有回执也不能续派。重新核权后在原派发补跑尚未启动的门禁，已有签发记录但实证丢失则停报，不可重放。终态封存后到 collect 前若源码已变必须停报，异议未裁决不得通过省略编号续接。用 retry 保留新派发号，重做预览并带原批最新 --resume、--record 和 --host-run。反馈绑定该父派发。失去可核实的会话时禁止续接。禁止向另一批借用会话、旧记录或已交回的 run。多批不使用 rebuild，格式修正回原会话。单次审批不得继承。
5. 整体追溯结束、状态按规则收口后再清理各派发和门禁记录，包括 .seal。下文单批关于修改简报、整单 ready 和重建的说明不适用于多批。实际宿主负责核实外发范围、可恢复性、同用户进程隔离及工具环境。

## 从调用项目根目录操作

下文未带 --story 的命令均为单批示例。多批只用上文的带编号流程和同版配套工具，按本批到期范围传入 --checks，按 work 中必答编号传入 --issues。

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

## 推荐使用带派发编号的新版协议

须将两个技能完整并排安装，审阅项目清单、工具、适配器与授权。复制或同时软链均可。老前台入口不带 `--checks`，仍按前述方式使用，旧记录不能接入新版。新版要求两端实际事件能证明型号和等级（含上述可推导等级），否则停报。真实客户端能力需另行验证。

```bash
w=.agents/skills/task-implement/scripts/task-worker.py
# 选择其中一项，型号已由负责人指定。这里假定清单有 unit、diff。
args=(gemini --model "${GEMINI_WORKER_MODEL:?}" --effort high --task brief.md --checks unit,diff --issues R1,R2)
# 或 args=(codex --model "${CODEX_WORKER_MODEL:?}" --effort medium --task brief.md --checks unit,diff --issues R1,R2)
python3 -I -B "$w" "${args[@]}"
python3 -I -B "$w" "${args[@]}" --start
# d 用实际启动回报的 dispatch，预览不保留记录。
python3 -I -B "$w" status "$d"
python3 -I -B "$w" wait "$d"
python3 -I -B "$w" result "$d"
# 需要取消时执行 python3 -I -B "$w" cancel "$d" 后 wait
# 同一任务续修，重新列全门禁与当轮问题，先预览再 --run 或 --start
python3 -I -B "$w" "${args[@]}" --resume "$session" --record "$record"
```

以下单批原生实施沿同一执行单、同一实施员、门禁和复审规则。原生宿主没有派发器时用普通 task-check 及下述人工核验，勿编造 dispatch。跨端 `--run` 同步，`--start` 由单次子进程持锁，不起服务。wait 阻塞在本次私有锁，是否能自动唤醒取决于宿主是否支持后台命令完成通知。无此能力直接前台 wait，不循环查 status。cancel 只写对应锁，由持锁进程检查并清理本轮客户端进程组，不向保存的 PID 发信号。取消或超时先向客户端进程组发 TERM，等待主进程退出最多 30 秒，再强杀同组残留。宿主单独执行的 host、已脱组门禁不一定随客户端退出。宿主强杀、父进程提前退出或进程脱组时须人工核实残留。异常失锁时可通过 status 标记 interrupted。status 只给状态，wait/result 再验当前证据。结束后逐项 task-check clean，再按从新到旧顺序 `python3 -I -B "$w" clean "$d"`，保留尚需续接或复核的父轮记录。

实施员首次按交付范围读定稿单（多批只读公共约束、本批和直接前置），续接核实版本并读未结原文、变更与最新裁决，调用 `python3 -I -B "$checker" run unit --dispatch "$d"` 等固定入口。在私有日志或获准的单独文档中按实施员协议逐验收 ID 对照生产路径、行为反例、同类输入与相邻路径、实跑用例和命令、计数/跳过/退出码、证据与缺口，禁止修改运行中的执行单。末答只交当轮编号、run 列表和逐项结论，如 `{"status":"done","dispatch":"…","runs":["…","…"],"issues":{"R1":{"outcome":"fixed","check":"unit"},"R2":{"outcome":"verified","check":"diff"}}}`。异议用 disputed，需附有可核实的独立依据，留主会话裁决。无代码变更也须交本轮验证。done 仅表示自动核验通过。主会话仍核对真实收集、跳过和异议，独立审查不得省略。

在 fish-996 仓根用 `python3 -I -B tests/test-loop.py` 离线自检两端真实事件处理、末答解析、proof、宿主交接与续接。只使用合成客户端。末答为单个 JSON 对象（最多 8192 字符，可整段套一层 JSON 围栏），禁止夹叙、重复键或拼接。format 的 stage 区分 event（事件结构）、terminal（流未结束或末答类型、长度）、parse（单对象解析）、fields（回包字段）。按 dispatch 查 status，只有 rebuildable 才考虑手工重整，其余核查错误后原会话续接。候选不能代替证据。

错误码用 wrong-dispatch、task-changed、config-changed、issues、invalid-evidence、stale、failed-gate、missing-gates、review-skip、client-identity、format、client、timeout 等区分。已核实客户端身份和事项、只是漏交运行编号，或无事项且仅收到无法解析的单个裸标记（1–128 位英文字母、数字、下划线或连字符）时，可用 `python3 -I -B "$w" rebuild "$d" "$unit_run" "$diff_run"` 重整同一快照、同轮已有记录，不重开 CLI。发现跳过，人工逐项核实原因和定稿豁免后才可在末尾加 `--review-skip "$unit_run"`（列全有跳过的编号）。漏交 runs 键或空列表仍须核实本轮事项与 proof。重复键、夹叙、拼接、污染围栏及可能包含派发信息的残片不允许重整。不重用缺证、漏项、失败或过期结果。缺少原始编号时须由原实施员复测。

### 两条受限验证路径

仅信任项目静态适配器。例中外部 ID 和 gate 均为 integration，检查程序能输出有效计数。适配器与命令须经独立审查，以下为项目 `scripts/worker.py` 示例。

```python
import runpy
worker = runpy.run_path(".agents/skills/task-implement/scripts/task-worker.py")
worker["HOST_GATES"]["integration"] = dict(kind="test", gate="integration", timeout=180,
                                         argv=["python3", "-I", "-B", "scripts/integration.py"])
worker["REQUEST_GATES"]["integration"] = "python3 -I -B scripts/integration.py"
worker["HOST_COMMANDS"]["integration"] = "python3 -I -B scripts/worker.py host integration --dispatch"
raise SystemExit(worker["main"]())
```

```bash
w=scripts/worker.py
args=(codex --model "${CODEX_WORKER_MODEL:?}" --effort medium --task brief.md --checks unit,integration)
# 宿主路径。按上述预览和批准流程运行。收到 needs_host_check 后，宿主逐项复核并获授权再执行。
python3 -I -B "$w" "${args[@]}" --run
python3 -I -B "$w" host integration --dispatch "$d"
# 明确传回 host 输出的 run（失败同样可传回原实施员诊断），多个外部项重复 --host-run。
python3 -I -B "$w" "${args[@]}" --resume "$session" --record "$record" --host-run "$run" --run
# 客户端路径。另获授权，单轮只请求一项。单批预览与执行的派发编号不同，多批共用 next 或续接时预留的派发号。
python3 -I -B "$w" "${args[@]}" --request-gate integration
python3 -I -B "$w" "${args[@]}" --request-gate integration --run
```

每个 HOST_COMMANDS 命令中的 ID 与其 gate 须互相匹配，派发、宿主执行与回验均核对。仅宿主映射可省略该命令，其 ID 和 gate 均不得挪用已登记的命令。宿主按仓串行。blocked/busy（退出 2）表示未启动、未占用本派发该 ID。先核实锁已释放、当前版本和授权，再人工决定是否重发。已启动含失败均不可重放。红测需宿主时先只交测试，锁定未修版本。宿主逐项核对权限、映射和版本，失败也经 --host-run 交回原实施员查私有日志和断言，确认有效红测后才改生产，另行申请绿测及完整回归。禁止自动重试或继承审批。

客户端只直接申请本轮列出的完整 host 命令。审批由客户端提供，脚本不提权、不自动审批。一次派发每个外部 ID 仅执行一次，失败或拒绝后续接原会话重新申请。跨端手动交接仅在 needs_host_check 后接受当次声明的外部项和明确登记的 host_only 项，逐条显式授权执行；返回实际失败与受限阻塞分开。重新改动源码须重新跑当前阶段完整门禁。跨用户、环境不同、父记录已清理或无法证明身份时不放行。

### 可选用量核查

多批只在已获该次采集授权时加 `--usage-delta`，汇总按原批次协议中的实例、派发和公共角色逐项给出授权范围。以下旧版按路径格式仅适用单批。

`python3 -I -B "$w" usage "$d1" "$d2" --metrics /tmp/task-usage-XXXXXXXX.jsonl` 只读显式选定的同 Story 派发与可选导出。二者可单用。导出由宿主提供，限当前用户独占 0600 常规文件、256 KiB、最多 256 个不同事件。只用逐次增量，杜绝累计快照、同一调用多编号及原始对话。

宿主在每次角色交回时，按 Story、角色和轮次登记获准的本次增量，给独立计数区间分配稳定 source，重传沿用同一 id 和 source。旧事件省略 mode 和 source 时视为增量、以 id 作来源。相同 id 内容冲突、同一来源换编号或非 delta 模式均拒绝。若只有累计快照，仅在同一计数器、相邻边界可核实且未重置时先取差；其余计数留 null。禁止从私人日志提取历史。未声明的重复来源无法自动识别，导出前由宿主核对。

下例为合成数据。先按实际授权替换四条增量，跨端有派发时删去 implementer 行，改在 usage 后逐个列派发编号。退出前按追溯要求清理该文件。

```bash
umask 077
metrics=$(python3 -I -B -c 'import tempfile; print(tempfile.NamedTemporaryFile(dir="/tmp",prefix="task-usage-",suffix=".jsonl",delete=False).name)') || exit 1
cat > "$metrics" <<'EOF'
{"event":"token_usage_record","story":"brief.md","id":"d1","role":"designer","round":1,"mode":"delta","source":"part1","input_tokens":9,"output_tokens":2}
{"event":"token_usage_record","story":"brief.md","id":"c1","role":"coordinator","round":1,"input_tokens":7,"output_tokens":1,"calls":1}
{"event":"token_usage_record","story":"brief.md","id":"i1","role":"implementer","round":1,"input_tokens":12,"cached_input_tokens":3,"output_tokens":7,"reasoning_output_tokens":2,"elapsed_ms":600}
{"event":"token_usage_record","story":"brief.md","id":"r2","role":"reviewer","round":2,"input_tokens":null,"output_tokens":4,"wait_ms":400}
EOF
python3 -I -B "$w" usage --metrics "$metrics"
```

只汇总所列事件。Codex 旧式逐轮完成事件兼容无标记计数。agy 未标记的会话计数增量不明，记未知。带标记时须同时有 mode=delta 与有效 source（1–64 位英文字母、数字、下划线或连字符），只保留来源摘要。明确累计或标记不全的计数记未知。不同派发或导出重复使用同一来源（含派发编号）时拒绝。示例设计 11、协调 8、实施 19，复审及总 tokens 未知。elapsed_ms 合计是已记录区间之和，重叠时不能当作端到端耗时。calls 和计费以实际来源为准，令牌数不能替代账单。

角色 designer、coordinator、reviewer、implementer。选择派发记录后禁止重复导入实施员。按派发编号、事件 id 分别去重，后者冲突拒绝。tokens 只加输入输出，缓存及推理是子集。等待时长由宿主显式提供，elapsed_ms 是客户端整轮墙钟时间。调度记录没有调用数、等待或轮询实测时留空，不拿派发次数折算调用。dispatches 和 blocked 仅统计选中派发及其中受阻的次数。gates 加总选中派发通过组装的门禁和显式导入的各次门禁数。roles 按角色、by_round 按角色及轮次小计，派发从 1 开始按续接链递增，导入按 round 分组。同组任一条指标缺数则该组对应小计未知。未知值用 null，不推算成本或节省。

### 新版覆盖表和返工证据

每次启动由调度器在仓外创建私有文件。实施员按 TASK_LOOP.proof 指定的路径原地写入以下 JSON，保留 inode、0600 和唯一硬链接，UTF-8 最多 64 KiB。初次交付也须填写 coverage。无问题编号时 issues 用空对象。内容限定为脱敏后的命令、结果和可核实依据。

```json
{
  "dispatch":"本轮编号",
  "coverage":"A1 | 生产入口及结果 | 行为反例 | 同类输入与相邻路径 | 实跑测试和命令 | 计数、跳过、退出码、run | 缺口",
  "issues":{
    "R1":{"case":"用例名","red":"未修版本及差异、修前命令、失败断言及退出码","green":"修后同用例命令和结果","regression":"回归命令及证据"},
    "R2":{"basis":"核实或异议的文件、行号、规范或实测依据"}
  }
}
```

R1 演示 fixed，R2 演示 verified 或 disputed。末答 issues 仍逐项给 outcome 和 check。程序验证编号和必填字段，回报 proof 路径，保留证据摘要并在 result、wait、rebuild 复核，缺失或被替换时报 issue-proof。主会话须亲读文件，核对修复前后是否同一用例、证据是否真实，留异议给独立审查员复核。遇到 review-skip 或漏填编号，candidates 仅提供当前可核验的运行编号，不代表验收通过。可用 task-check result 核实；重整时不重复提交已用 --host-run 交回的成功编号。运行索引仅保留每个普通门禁最近一次成功编号。记录清理会同时清除本轮覆盖表和候选索引，先完成追溯。

客户端事件报错为 client，事件结构无效为 format，身份矛盾为 client-identity。客户端审批路径须仍有持锁且未取消的派发。独立宿主路径限已交接的 needs_host_check，宿主入口收到 TERM 会等待门禁清理并将记录标为 interrupted。用量中不可能的子集（缓存大于输入、推理大于输出）在客户端记录里标未知，导入时拒绝。

## 送审条件

一次交接只解决当前阶段。普通项由实施员跑，受限时交 needs_host_check。宿主核权、复查实际命令、串行运行并通过 --host-run 把失败或成功结果送回原会话。失败只供原实施员诊断，不计成功。受阻和轮询不出具送审结论。不要为回传证据编辑绑定中的执行单或仓库。

- 续接可加 `--feedback /tmp/task-feedback-XXXXXXXX.json`。由协调者新建 0600、单链接普通文件，内容形如 `{"dispatch":"上次派发编号","text":"编号、原文、裁决及本次缺口"}`。父派发、执行单和清单须匹配。仅 text 进入本次提示，最多 8192 字节。外发前单独核对授权并去敏。追溯后清除此文件。契约真有变化要更新执行单并重新验证，勿拿旧绿证凑数。
- 可信项目适配器可把普通门禁的完整固定定义登记到 HOST_LOCAL，以检查 ID 作键。显式 `--host-only unit`（多项逗号分隔）只改变本次执行方。必须与清单逐字段相同。宿主仍逐项核准后运行 `host unit --dispatch "$d"`，无客户端审批捷径。运行中不允许普通通道代跑这些项。适配器还可用 NATIVE_HOST 显式登记可由原生宿主独立核准运行的外部 ID。两张表默认空。命令路由不构成权限隔离。
- 为便于复盘，每次显式给 `--review-round 1`（1–1000）。usage 原 round 是派发序号，by_review 按目标送审轮汇总，未指定为 unknown。显式角色导出按其 round 归入。不要用派发次数推算调用数或成本。
- 定稿单可逐行声明关键子条件，格式为下例。ID 唯一，英文字母、数字、下划线或短横线，最多 48 字符。最多 128 项。每条绑定一个测试门禁及其独有的完整通过行，支持 TASK_CASE 或 MM_CASE，标记名称限 1–96 个 ASCII 字母、数字、点、冒号、短横线、下划线。测试只在核实实际效果后输出该行一次。检查类命令不作行为证明。

```text
<!-- task-case A unit TASK_CASE saved ok -->
<!-- task-case B unit TASK_CASE resumed ok -->
```

跨端仍按 TASK_LOOP 模板填写原 proof 文件，保留 dispatch、coverage 和 issues，额外填下例 cases。未结异议须裁决后再申请。运行成功的 result 或 wait 重新核实整套证据，单批有声明时才可得到 review=ready。多批有自动条件时最多得到 review=batch，仍须由主会话按协议核验当批及最终整单。status 只用于轮询。未声明的旧单仍可 done，须按原验收表人工核对。

单批原生宿主用 `run` 获得普通编号，对明确登记且获准的外部项可用 `python3 -I -B "$w" native-host ID` 取得编号。将下列结构独立写入私有 0600 文件，再用 `python3 -I -B "$w" ready brief.md /tmp/task-proof-XXXXXXXX.json "$run"` 核对。原生只接收本仓未绑定派发的当前成功记录，最多 32 项、无跳过。未声明、过期、重复、补造或缺执行行均不通过。追溯后另清理该文件及本次运行记录。两个私有文件均限 64 KiB，文件名随机段 6–32 个字母、数字、下划线或短横线。

```json
{"cases":{"A":{"entry":"首次保存","counterexample":"重复写入","effect":"只写一条","adjacent":"同号重放"},"B":{"entry":"重新打开","counterexample":"丢失原编号","effect":"核对后仍显示原号","adjacent":"其他账号不可见"}}}
```

自动结果只表明声明的结构和运行证据齐备。它不证明测试内容正确、范围完整或拥有审批。协调者和独立审查者仍须核对未自动声明的条件、断言、原版失败、最终全量及授权。不能通过删声明、缩减门禁或改成手工勾选绕过已有条件。
