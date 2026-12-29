# 批次计划 v1

仅多批按需读取。一份定稿单，公共约束与契约只写一次。每批有独立可观察结果，模块限制改动范围。按数组顺序串行，全仓同时一个写入者。动态记录留在仓外。

## 安装能力

在目标 Git 仓根，从同一个可信安装目录调用脚本，保持安装路径原样，勿手动跟随单个技能的软链切到源码仓。开工前运行 `python3 -I -B "$skill/scripts/task-batch.py" capabilities`，skill 指 task-implement 目录。协议 1 要求同根安装 task-review-loop。若有 .agents/task-check.json，须另装同版 task-check。多批涉及跨端时再加 `--external`，必须有已审核的项目清单和新版派发器。缺失、旧版或结果非 0 先停报。能力检查只读，不验证真实宿主身份、审批、适配器或客户端行为。实际适配器仍需按指定批次预览核对，不能直接把新单传给旧客户端。

## 声明与核对

下篇独占行放一个如下围栏。文件开头的单个 UTF-8 BOM 不影响多批识别。严格 JSON，不加注释、重复键、额外字段或可执行命令。上限 65536 字节。C1 引用 §5，a、b、g 对应 §7 三行人工验收。

```task-batch
{
  "version": 1, "contracts": ["C1"], "acceptance": {"a": [], "b": [], "g": []},
  "batches": [
    {"id":"A","goal":"空值展示默认名称","needs":[],"scope":["src/label"],"contracts":["C1"],
     "owns":["a"],"joint":[],"checks":[],"risk":"low","checkpoint":null},
    {"id":"B","goal":"导出时沿用展示名称","needs":["A"],"scope":["src/export"],"contracts":["C1"],
     "owns":["b"],"joint":["a"],"checks":[],"risk":"medium","checkpoint":"R1"}
  ],
  "final": ["g"], "checks": [], "pause": []
}
```

- ID 使用 1–48 位英文字母、数字、下划线或连字符。2–64 批，needs 只列更早的直接依赖。goal 和 scope 的各条文字为 1–512 字符，仅作说明。contracts 引用顶层已定义的契约。
- acceptance 为全量验收索引（最多 256 项），核对正文。每项唯一归一批 owns 或整单 final，joint 列本批到期的早期项。每批至少一项主责。值为对应 task-case ID 数组，每个标记只绑定一次。空数组要求独立人工证据，部分可自动证明时把手工条件另列 ID。
- checks 只列已审核项目清单的固定 ID，须含主责和联合标记所需的门禁。顶层 checks 记录整单追加门禁，含 final 所需项。最终执行全部批次与顶层门禁的并集。无清单时各 checks 为空，按项目原命令人工逐项核实，保留命令、断言、计数和证据。
- risk 取 low、medium、high。checkpoint 填独审编号或 null，同编号仅用于连续组，在末批核验后到期。pause 列用户要求完成后停下的批次，空数组表示通过关口后自主推进。
- 从项目根运行 `python3 -I -B <task-implement>/scripts/task-batch.py inspect docs/handoffs/example.md` 预检，显式主会话实施加 `--main`。仅对照冻结计划，无写入、审批或派发。退出 2 时停止。声明损坏、版本不支持或期望多批却未读到 multi 均禁止降级。旧工具不会主动拒绝多批，调用前核实宿主、适配器和协议均支持批次，缺失则停报。

## 由可信主会话推进

以下子命令接在 `python3 -I -B <task-implement>/scripts/task-batch.py` 后。只有主会话持有当前 story 与 revision，禁止把版本令牌交给实施员。脚本与人工调用者共用本机权限，不能隔离同一用户下的恶意进程。

1. 确认策略、开工与权限后，`start work.md` 绑定当前 Git 仓根、项目、执行单、清单和计划。保管返回的 story 与 revision。每次成功写入换用最新 revision。旧版本、丢失、替换、版本不明或中断回执丢失都停报，核对私有记录及原写入者，不能猜测、重建或自动重试。
2. `show STORY REVISION` 查询。向 `apply STORY REVISION` 的标准输入传一个 JSON 对象，如 `{"op":"next"}`。next 只在 pending 且源码、前置交付和入口匹配时保留一个新派发号，不启动真实客户端。核实授权和身份后才能实际派发。重入被拒。底层仓锁覆盖原子状态更新，宿主还须保持整段实施期间无其他写入者。
3. 交接给当批实施员时，从冻结单取得公共约束和本批目标、范围、契约、验收项。dependencies 仅含直接依赖。报告 `deliver` 要带 batch、dispatch 和 summary。summary 只给仓内相对源码 entry、可核对的 symbol 及 counterexample 编号，evidence、gaps、impact 分别列私有证据索引、缺口编号、影响契约编号。发送前人工脱敏，核对源码含义及调用关系，不能只看符号命中。长日志和反馈正文不得进入摘要。
4. reported 仅表示收到报告。主会话独立核验后用 verify 传 dispatch 与核验依据 evidence 编号，不能以模型声明代替。到期独审先进入 checkpoint，最后一批结束到 awaiting-review。等待宿主或阻塞用 host 或 block 传 dispatch，返回原会话后再核验。
5. `{"op":"pause","after":"B"}` 在 B 及到期检查点通过后暂停。错过目标在最近安全边界暂停。明确继续后仅一次 continue。立即停止先停实际进程，stop 登记停机请求，运行中须核实已停才用 stopped 带 dispatch 确认。原写入者状态不明禁止释放或重派。cancel 仅在无运行者时取消，clean 仅在取消或用户验收且整体追溯结束后按当前版本清理。保留共享仓锁。

记录位于仓外 `/tmp/task-batch-设备号-目录inode.json`，只接受本人 0600 单链接常规文件，上限 1 MiB。源码指纹绑定 HEAD、索引及非忽略文件元数据，忽略项和工具环境另核。清单、执行单或共享契约变更须重新裁决与绑定。

### 核验退回、暂停与异常停写

- reported 时核验失败，用 `{"op":"return","dispatch":"当前派发编号","issue":"R1"}` 登记原问题索引，按 blocked 续接。用 retry 取得新派发号，原节点处理原文和裁决。不得借此跳过未通过项。返工后再续接保留最初交付版本和问题，更新当前版本。按正常核验进度判断暂停点是否已过，返工游标不回退该进度。迟到的暂停在已保留但未启动、已阻塞或等宿主时立即生效。仍在实施或已 reported 时可交回并完成核验和到期检查点，通过后暂停。核验退回、受阻或等待宿主时先暂停，明确继续前不可续派。已消费的暂停点不随返工重复触发。
- 记录以历史索引引用直接前置，1 MiB 中预留 8 KiB 给停写和取消。冻结单或清单变动禁止推进。仍持有效令牌时允许 stop、stopped、revoke、cancel、clean，仅用于标记原进程已停及清理旧记录。先核实实际停机，保留追溯材料，不能用恢复命令把旧状态转成新单。
- 同目录 .active 占位绑定活动 story。状态丢失不能自动重开。仅主会话在确证原写入者已停、旧记录确实丢失且已获准放弃追溯后，可对原 `abandon STORY` 通过标准输入传 `{"stopped":true}` 清理占位。只要状态仍存在或实例不符即拒绝。两份文件均丢失、令牌不明或占位损坏时须人工核实隔离，禁止自动派发。不能仅凭磁盘文件推断进程状态。

### 共享入口发生变化

A 已交付后，B 在同一文件追加函数并通过核验，A 原入口的指纹可能已经失效。主会话在 pending、checkpoint、awaiting-review 或 correction 看到 stale_entries 时，先确认变更来自已核验交付，再提交 `{"op":"refresh"}`。工作区有未核实变化、暂停、撤权、仍有写入者或问题未裁决时不得刷新。刷新只按计划顺序加入前置和已交付调用方的复测，保留原有 repair、未结裁决和续接身份。先依 queue 回各批原会话 retest，按最新依赖提交并核验才更新版本，禁止直接覆盖历史证明。复测中发现缺陷用 escalate 重新归责。共享入口又有修改时重新核对失效清单。受影响的检查点和最终送审须先消除失效入口，复测不消耗复审轮次或清除暂停点。

## 原生身份与资源

start 后首次 next 前，由可信主会话提交一次策略。以下是合成示例，目标值需换成实际已确认策略。未指定外部通道只用 native。overrides 按批次 ID 给完整策略，replace 只列事前允许在原节点失效且已停写后按相同策略换人的批次。

```json
{"op":"strategy","default":{"channel":"native","client":"fixture","model":"test-model","effort":"medium"},"overrides":{},"replace":[]}
```

next 返回 reserved、dispatch、target 和 expected。首次 expected 为空，创建干净节点，先让它等候。续接按 expected 精确找回节点。用宿主真实观察填入下例，不能照抄目标。clean 首次为 true、续接为 false。available 核对可用槽位和节点，authorized 核对本次开工及范围，resumable 记录能否释放后恢复。缺少观察、能力或授权停报，只有绑定为 running 后才让节点动工。

```json
{"op":"native","dispatch":"派发编号","observed":{"channel":"native","client":"fixture","model":"test-model","effort":"medium","node":"N1","session":"S1","clean":true,"resumable":true,"available":true,"authorized":true}}
```

- 实际进程停写后才登记 block 或 host。交回诊断或宿主结果时用 retry 带最后 dispatch 再绑定原节点，不重用审批。批内已改共享入口仍沿用原交接，停写后源码变化则停止。repair 带主责 batch 和获裁决的 issue，交接 delta 中的版本和需复读的入口索引。索引是保守线索，另传实际相关差异、原问题与变更契约、下游回归清单，不外发其他会话或原始日志。
- 回收前用 release 带 batch、node、restorable，只有原记录和当前核查均可恢复才允许释放。原节点确实失效且已停写时，在 reserved 用 replace 带 batch、原 node 和 stopped=true，保留原身份，再绑定全新会话。无预批规则停报。撤权用 revoke，立即停止原写入者，核查停机。工具不代替实际宿主停机、身份核实或权限控制。

## 逐批核验与整单门禁

读取 reserved 或 running 的 required。机器条件包括 owns、到期 joint、共享契约的直接前置自动回归。额外人工回归在定稿时列入 joint。最终全部 acceptance 和所有 checks 的并集都必须验证。核验前确认无未结缺口，人工记录按真实私有证据逐条核实。以下示例只说明结构，不能作为实证。

```json
{"op":"verify","dispatch":"本次派发号","evidence":{"manual":{"a":{"entry":"api.py lookup","effect":"返回默认名称","counterexample":"空值未处理","adjacent":"导出","reference":"手工证据编号","authorized":true}},"cases":{},"runs":[]}}
```

- 当批原生自动项由获准人员运行 `python3 -I -B "$check" run unit --story "$story" --dispatch "$dispatch"`，check 为 task-check.py 路径。按 required.cases 逐 ID 提交 entry、effect、counterexample、adjacent。runs 填本次真实门禁编号。无清单时只填 manual，无 case 或 run 必须显式给空对象或数组。
- 跨端在 collect 后用相同 verify。manual 仍由主会话交回，cases、runs 给空，由脚本直接从封存的本次 worker proof、run 和宿主交回中核验。review=batch 只表示当批机器条件，不代表整单可送审。跨端申请宿主和原生手工证明不可互换。
- `history STORY REVISION BATCH` 只查询交付时的来源、版本、摘要、断言和证据索引。assertions 保留本人私有的逐项断言，按需核对，不整份传播。history 不可用作当前门禁。保留原始证明和日志供独审追溯。旧 run 被 task-check 标记 stale 时仍保留交付事实。
- 等待整体验证时用 apply 传 `{"op":"final-start"}`。在同一源码上使用返回的全新 dispatch。普通 unit 由宿主重跑下列第一条。第二条用于已登记原生外部门禁。第三条用于混合通道中原跨端适配器专属的已核验宿主门禁，origin 是主责批次的已核验跨端派发号，必须有该 gate 的真实宿主来源。每个受限操作单独核权，使用可信项目适配器，不能从计划获取权限。只有受信任的宿主可运行这些命令。

```bash
python3 -I -B "$check" run unit --story "$story" --dispatch "$final"
python3 -I -B "$adapter" native-host "$key" --story "$story" --dispatch "$final"
python3 -I -B "$adapter" host "$key" --story "$story" --dispatch "$final" --origin "$origin"
```

- 已修复的宿主红测即使来自计划外追加检查，也保留在该批历次复测与最终 required.checks 中。按最终 required.host_origins 选择该项最新核验派发，经获准适配器重新执行原固定定义。即使同名普通检查也不能替代 host_only。环境变化后重新实跑，命令定义变化则先停报核对。每个最终派发中每个宿主门禁只执行一次。按上例将 op 改为 final，dispatch 取本次最终派发号，manual、cases、runs 均按整单填齐。失败后同版重测用 final-retry 换新号并全部重跑。暂停在最终验证或待审期间，若旧证因环境或日志变化失效，普通 continue 不会放行。明确获准继续并重新核对操作权限后，用 `{"op":"continue-final","authorized":true}` 从原实例恢复到不可送审的 final-checks，按新编号重跑全部门禁。不能借此跳过撤权、未决问题或源码变化。源码已变先裁决影响。review-pending 仅允许进入独审，纯手工状态为 manual。每次返回待审状态（含 show 和 continue）均复查当前最终证据及跨端宿主来源。日志、环境或来源失效即拒绝。最终阶段的迟到暂停即时生效，撤权后禁止送审。

## 检查点、正式复审和验收

由可信主会话操作 apply。需要并排安装 task-review-loop，事先核对可信脚本。审查员仅按协议只读工作，不持状态令牌。主会话核对真实会话、只读约束和实际 High。工具记录宿主实证，不能自行证明节点隔离或用户授权。

1. 连续共用一个 checkpoint 的批次在组末进入 checkpoint。经独审通过才能跨组；组内暂停不宣称整组通过。最终全量通过后从 review-pending 另开从未参与该 Story 的独立 High 正式首审。每轮以完整影响范围审查，先独立推导再核验。除原审查员在同一阶段续审外都要新会话。主会话按项目规则另核对可用的 T_CUR 和增量。工具调用只读 review-state.sh 前后复核 STATE 及源码。
2. 主会话以真实身份提交 review-start。按 reviewing.scope 复核，review-finish 传本次 reviewing.id。six 六项逐条给有依据的核查结论或去敏证据索引。不适用写具体原因。confirmed 覆盖 reviewing.pending 全部旧编号，包括有异议或未修全的问题。未修全的同时保留原编号或根因，再列入 findings。示意结构如下。

```json
{"op":"review-start","reviewer":{"node":"audit-node","session":"audit-session","readonly":true,"clean":true,"effort":"high"}}
{"op":"review-finish","review":"本轮编号","six":{"wiring":"入口证据","resources":"资源证据","boundaries":"失败路径","tests":"实跑证据","evidence":"文档复核","readonly":"只读快照"},"confirmed":{},"findings":[]}
```

3. findings 每项按下例给原文，稳定编号最多 32 位。root 是相同阻断共享的稳定根因 ID。first 为首次存在批次，无法判断填 null。owner 按证据落到提供方或误用的调用方，无法裁决时停报。affected 列额外复测批次。cause 取 missed、incomplete、introduced、evidence、unknown，分别为首版漏检、已报未修全、修复引入、证据遗漏、无法判断。severity 取 blocker 或 must。多项逐项登记，设计遗漏先由主会话裁决。包含隐私时以逐字保留的私有原文索引替代传播敏感内容。

```json
{"id":"R1","root":"lost-id","text":"B 入口忽略空标签","owner":"B","first":"B","affected":["A"],"severity":"must","cause":"missed","logic":true,"tests":["tests/label_test.py"],"evidence":"复现索引"}
```

4. decision 逐项用 `{"op":"rule","issue":"R1","decision":"repair","basis":"裁决依据"}`。dismiss 也须给依据，再由独审确认。主会话审前发现的已交付问题用 register 带 finding 与 basis 登记。最终全量失败停在 final-checks 时同样适用，在 finding.evidence 写失败 run 或人工证据索引，保留原派发。按主责修复并复测后用 final-start 重跑，禁止在最终核验阶段直接改生产。跨端 disputed 先保留编号，用 adjudicate 带 issue、原文 text、decision 和 basis；reported 时另用 return。续派必须传 --issues 覆盖 work 中的主责问题和裁决编号。接受异议交回 verified，维持修复要求交回 fixed；已明确逻辑缺陷必须按下列红绿流程处理。
   - 原生返工未复现时在 running 提交 `{"op":"dispute","dispatch":"当前派发","issue":"R1","basis":"可复核依据"}`。跨端按 done 结构交 disputed 与 proof 中的依据。无红证的逻辑异议在 collect 后停在 blocked，有自动条件时终态为 error 也须 collect。若首次格式有误（如缺自动条件），无 proof_digest 的 error 先 collect 再 retry，原派发要求的编号保留在 work.required_issues。必须由原会话带齐 --issues 补正，未封存的异议不得裁决。已封存的证明丢失、替换或改写则停报。正式异议先裁决再 retry，原会话续接。dismiss 后原生 deliver 再提交 `{"op":"verified","dispatch":"新派发","issue":"R1","basis":"复核实证"}`，跨端新派发按 verified 交回。维持 repair 则仍须按下文补真实红绿。独审重查异议和裁决。
5. correction 按 queue 计划顺序先上游后下游，repair 带 batch、issue，retest 只带 batch。回原节点。代码变化按显式影响、共享契约和依赖链扩大复测，已有缺陷保留 repair。有疑问扩大 affected，不以自动集合代替实际调用方核查。复测不得改源码。若复测发现本批或上游缺陷，先 block，原版保留，用 escalate 带 dispatch、finding、basis 重新分派。首次实施在整个重试链均未改源码时发现上游问题（停写、宿主交回和预批替换都不重置编辑事实），同样先停写，原生 block 或跨端 blocked 后 collect，再 escalate 到已交付的上游。修完已交付部分后用 next 按新依赖回到被中断的原会话，跨端带原 blocked 的 --record 和 --resume。每次 verify 均保留旧实证，更新当前依赖绑定。
6. 明确逻辑缺陷执行前核对 tests 全是获准测试文件。红测前仅这些路径可变，其余源码及原入口指纹须与派发一致。原生在 running，跨端在仅补测试并 blocked 或 waiting-host 后提交 red。跨端以实际签发判定宿主来源。无论是 waiting-host 后执行，还是本轮 --request-gate 已获准并执行后交回 blocked，command 均填具体检查 ID，evidence 填该项本次签发的失败 run，assertion 填日志里实际出现的失败片段。超时、环境异常和非目标失败不作红证。尚未完成红测可在原会话继续诊断，重新申请权限并实跑，不得拿旧 run 报新派发。本轮有宿主签发或 work.indexed_red 为真时，并存的本地红测须提交本派发真实 task-check 失败 run 以区分来源。其他普通本地命令仍可提交人工索引。即使另一门禁同退出码也不能借号。宿主红测的检查 ID 加入后续每次派发的 required.checks，即使在原计划外也不可漏跑。原 host_only 仍需逐次带相应 --host-only，由宿主重新核权。跨端 fixed.check 必须为该 ID，green.evidence 填本次或直接父派发经 --host-run 交回的该项真实成功 run。登记与交付都复核原失败和当前成功的来源、签发索引、日志、版本、执行环境和红测文件摘要。保存未改生产版、实际差异、命令和失败断言；未复现不得修。红测登记后再续接，reported 后提交 green，case、command 必须相同且有同类回归。跨端 fixed 的 proof.case 同步使用该 ID。随后核验 verify。red 和 green 各保存已登记且存在的 tests 文件摘要。主会话和独审对照测试差异与日志，确认原断言仍在且实际执行。

```json
{"op":"red","issue":"R1","dispatch":"修前派发","case":"test_label","command":"unit","assertion":"空标签未触发默认值","exit":1,"untouched":true,"evidence":"红测索引"}
{"op":"green","issue":"R1","dispatch":"修后派发","case":"test_label","command":"unit","exit":0,"regression":"相邻调用回归","evidence":"绿测索引"}
```

7. 每个检查点最多 2 轮，正式复审最多 5 轮。连续两轮同一阻断或达到上限未通过进入 halted，立即停报。暂停、变更人员、宿主重试和审前退回不重置或增加审查轮次。正式退回后修复、复测，再 final-start 重跑全量；保留已经通过的检查点历史。正式每轮在 reviews.formal 中保留 final_dispatch 和 final_proof。用 `history-final STORY REVISION 派发号` 回读当次通过的最终证明，包含 run、断言和人工索引；仅作历史追溯。正式通过进入 acceptance。明确用户验收后才可 `{"op":"accept","confirmed":true,"reference":"真实用户验收依据"}`。收口前保存追溯，核实实际节点停机、回收资源，accepted 或 cancelled 之后才按归属逐项清理。

## 按实例核对授权用量

多批跨端默认不记录客户端 token。用户授权具体派发采集时才在该次预览和实际运行显式加 --usage-delta。后续派发不继承。只采用客户端明确的 mode=delta 与有效 source；未标记和累计记录均未知。客户端来源和可选事件 ID 只存摘要。

在清理前，只读当前获准的实例和逐个选定的派发。不扫描私人历史、厂商配置或未选 worker 记录。使用 task-worker.py，即使纯原生没有 task-check 清单也可使用。示例中的文件为本次获准的私有脱敏增量导出。

```bash
python3 -I -B "$w" usage --story "$story" --revision "$revision" \
  --dispatch "$native_dispatch" --dispatch "$cross_dispatch" --metrics "$metrics"
```

- 可省略 metrics。只核对公共角色导出时可省略全部 dispatch。跨端编号须在派发时已授权。原生实施员须同时显式指定派发并提供对应的增量行。每个 Story 单独汇总，不把旧单按路径的 usage 命令用于多批。
- 文件为 /tmp/task-usage-XXXXXXXX.jsonl，限本人 0600 单链接常规文件、256 KiB、256 个唯一事件。每行用真实 ID 替换以下示意值。原生实施阶段 stage 取 implementation、repair、retest、pre-review、host-return 或 retry，round 为本批派发序号，须与记录相符。没有导出行或未知计数记 null。不得把同一段累计快照当增量。不得重复上报跨端实施员。
- designer 或 coordinator 的公共项将 batch、dispatch 设为 null，阶段取 design、coordination、pre-review、wait、handoff 或 gate。reviewer 使用 batch=null、dispatch=实际审查编号、stage=正式 formal 或 checkpoint:检查点编号，round 对齐该阶段轮次。channel 取 native 或 external。

```json
{"event":"token_usage_record","story":"实例编号","id":"e1","source":"interval-1","mode":"delta","role":"implementer","channel":"native","dispatch":"派发号","batch":"A","stage":"implementation","round":1,"input_tokens":10,"cached_input_tokens":3,"output_tokens":4,"reasoning_output_tokens":1,"calls":1,"wait_ms":2,"handoff_ms":1,"elapsed_ms":20,"gates":1,"gate_ms":5}
```

selected 仅为本次选中项的小计，coverage 列未选派发与缺数，groups 按角色、批次、通道和阶段轮次分组。defects 仅按选中修复交付的主责和根因统计首次发现阶段。id 和 source 为 1–64 位英文字母、数字、下划线或连字符，跨角色与批次不得重用，完全相同事件重传只计一次。已授权跨端派发按实际执行的本地 run 计数，包括同项重跑、失败和请求宿主前的检查。复用同一 run 不重计。宿主门禁归实际签发派发，子派发不重复计入。单次派发超过 128 次本地执行或缺少完整用量索引时 gates 为未知。缓存和推理只作子集。若提供 start_ms、end_ms，差值须等于 elapsed_ms。interval_ms_sum 含重叠区间，不代表墙钟耗时或账单。缺数不作节省推论。追溯结束后由导出者按归属精确清理。
