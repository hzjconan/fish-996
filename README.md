# 🎣 fish-996

> **Automate the boring stuff, escape 996, and go fishing.**  
> 用自动化和 AI 技能消灭重复劳动，把省下来的时间留给摸鱼和生活。

## 💡 这是什么？
这里存放了我在日常编程与项目开发中沉淀下来的 **Agent Skills / 模板 / 自动化脚本**。  
核心准则只有一条：**能交给脚本和 AI 干的活，绝不自己加班手敲。**

## 📁 目录结构
* **`/skills`**：遵循 Agent Skills 规范、可独立安装的共享技能（支持 Antigravity / Claude Code / Codex / Cursor 等）
* **`/templates`**：开箱即用的项目规则片段（`AGENTS.md` 接入模板等）与脚手架
* **`/scripts`**：技能安装脚本与日常防加班自动化小脚本
* **`/tests`**：脚本与模板一致性的跨平台回归测试

## 🧰 技能清单 (Skills)

| Skill | 说明 | 适用场景 |
| :--- | :--- | :--- |
| [`task-handoff`](./skills/task-handoff/SKILL.md) | 核对依赖和接口，起草、修订和定稿执行单 | 规划下一步，准备可独立实施的任务 |
| [`task-implement`](./skills/task-implement/SKILL.md) | 核验授权、按分工实施与返工、核实最终门禁 | 定稿开工、独立需求、外审返工 |
| [`task-check`](./skills/task-check/SKILL.md) | 可选的固定验证入口与机器证据 | 项目配置存在并经审核时按 ID 执行 |
| [`task-review-loop`](./skills/task-review-loop/SKILL.md) | 独立只读复审，核验快照与六类风险，正式最多 5 轮 | 实施或返工后、确认验收前 |
| [`brainstorm`](./skills/brainstorm/SKILL.md) | 多个独立 Agent 发散、匿名交叉质疑、综合收敛，可跨模型调用 Codex / Antigravity CLI | 方案选型、排障假设、产品点子 |

## 日常使用

安装三个 skill 并接入[项目规则](./templates/AGENTS-handoff-snippet.md)后，建议每个 Story 开一个新会话。在客户端把主会话思考等级设为 **High**。如果项目任务清单已写明需求，直接输入一句即可。

> 推进 Feature 001

**开工前确认实施方。单批不指定时默认由主会话设计、实施和返工，独立审查员只读复审。多批由独立实施员按批串行处理。** 自动选择会根据上下文和风险调整分工。对于尚未定稿的新任务，模型先起草执行单，通常保存在 `docs/handoffs/`，列出需要拍板的决策后等待你确认。只有你事先明确授权按推荐项直接定稿并实施、已回答实施方问题，且没有阻断时，才会跳过这次等待。

如果项目里没有对应的任务描述，直接写明目标和验收条件。例如「为文章列表增加收藏功能，刷新后保留收藏状态，先起草执行单」。如果客户端没有自动触发，可明确说「用 task-handoff 推进 Feature 001」。

### 单批小修复与多批交付

新 Story 按用户指定、项目「实施粒度」、自动判断选择。看能否独立验证、直接依赖、状态变化、环境和上下文负担。高风险缺陷仍可单批并严格独审。无声明的冻结旧单和无单的小改动沿用原入口，不加批次参数、记录或额外确认。

- **小修复**　「修复空标签的默认名称，保留非空输入。单批，主会话实施，获准开工。」按[短单示例](tests/fixtures/delivery/short.md)验证空输入和相邻规则。
- **多批**　「一份单，按 A 展示和 B 导出分批。原生独立实施员 Medium，B 后做检查点。定稿后获准开工，按计划继续。」默认按批创建独立会话，同一时间只有一个写入者。显式主会话实施与多批冲突时先核对。只确认一次默认策略与批次覆盖，另核开工、外发、宿主和用量权限。一个 Story 共用一份冻结单、一次整体验收和最终收口。
- **暂停与返工**　「B 后暂停」要求 B 核验和组末检查点通过后先停报。「继续这个 Story」仅在明确继续后恢复。导出暴露展示契约缺陷时回 A 的原会话修复，再由 B 的原会话按最新依赖复测。每个检查点最多 2 轮。整单在最新源码上重新跑全量，另派全新独立 High 完整首审，正式复审最多 5 轮。各阶段连续两轮同一阻断未结即停报。

从 fish-996 仓根复现两条离线示例。第一条独立复制安装，检查空值与非空值且不创建实例。第二条在临时 Git 仓使用软链安装和[协议中的 v1 计划](skills/task-implement/references/batches.md)，实跑停写、检查点、同一空白标签断言的修前失败与修后通过、下游复测、历史查询和收口。身份、裁决和用户确认均为合成事件。

```bash
python3 -I -B tests/test-batch.py Lifecycle.test_readme_single -v
python3 -I -B tests/test-batch.py Lifecycle.test_readme_multi -v
```

### 旧项目升级与精确恢复

1. 先保留本机适配修改和未结证据，核实旧写入者已停。旧单、旧 CLI 及旧 v2 父记录仍按原协议续接，无需改写。旧工具不认识多批声明，**调用前**先验版本。不要在运行中换脚本、改定稿单或用同名文件重建实例。
2. 采用下文方式 3 的[本地安装脚本](scripts/install-skills.sh)将 task-handoff、task-implement 与 task-review-loop 放在同一技能根。仅有独立任务需求时仍可单装。多批原生无清单时沿用项目命令和逐条人工核验。有清单或计划跨端时同根安装 task-check。复制升级前核对覆盖范围，`--force` 会替换选定技能目录。软链更新后也要核对路径和版本。用 `--with-rules … --update-rules` 刷新受管块，块外项目设置保留。
3. 下面示例改在**目标 Git 仓根**执行。全局或自定义安装时把 skills 换成实际安装目录，保留技能目录的软链路径。只读核对能力和计划，预期多批须得到 protocol 1 和 mode multi。缺能力、版本不符或旧适配器不接受批次参数时停报，禁止改成旧命令整单派发。

```bash
skills=.agents/skills
batch="$skills/task-implement/scripts/task-batch.py"
python3 -I -B "$batch" capabilities
# 只有涉及跨端时再核对下行，需要配套清单。之后仍须确认宿主能力、实际客户端事件、权限与适配器预览。
# python3 -I -B "$batch" capabilities --external
python3 -I -B "$batch" inspect docs/handoffs/example.md
```

多批仅由可信主会话按[状态、策略与核验协议](skills/task-implement/references/batches.md)操作。获准开工后首次 `start docs/handoffs/example.md`，再用 `apply STORY REVISION` 从标准输入逐条提交 JSON。保存 story 和每次成功操作返回的最新 revision。脚本记录决策和派发，不会常驻或代替宿主启动原生节点。

| 当前需要 | 实际入口与核对 |
|---|---|
| 按计划推进 | 先提交 strategy。每到 pending 核权后提交 `{"op":"next"}`，核对 reserved、dispatch 和 expected，再绑定真实节点。done 只触发核验。|
| 用户要求 B 后暂停 | 提交 `{"op":"pause","after":"B"}`。迟到时停在最近安全边界。明确继续后先 `show STORY REVISION`，确认 paused 再提交 `{"op":"continue"}`，按返回阶段继续。|
| 共享入口变动 | 在已核验的安全边界查看 stale_entries，提交 `{"op":"refresh"}` 后按 queue 依次复测，保留已登记的返工。未核实的工作区改动须先停报。|
| 返回上游 | 初次 B 未改源码且已 block 后用 escalate，整单门禁发现问题用 register。主会话裁决后按 queue 提交 `{"op":"repair","batch":"A","issue":"R1"}`。复测已交付的 B 用 `{"op":"retest","batch":"B"}`，尚未交付则 next。|
| 精确续修 | 原生按 expected 核实同一 node 与 session。跨端按[批次参数](skills/task-implement/references/external-worker.md)绑定 story、batch、revision 和最新父派发的 --record 与 --resume，重新核权。不得猜最近会话或借用其他批的 run。|
| 证据查询 | 在前述 Python 脚本后接 `history STORY REVISION A`，或 `history-final STORY REVISION 最终派发号`。历史只说明当时结果。整单须重跑计划门禁以及已补充的宿主回归，按 required.host_origins 核对来源。运行证据用 task-check.py 的 `result RUN` 复查当前有效性。版本令牌、关键原件或真实写入者状态不明时停报。|

### 示例：三个终端并行推进三个 Feature

以下为不同 Story 的单批示例。每个 Story 内仍串行写入。同一仓库并行开发时，建议每个终端使用独立的 Git 分支和工作树（`git worktree`），避免把其他任务的改动带入实施或复审快照。每个终端各开一个新会话，按下表设置等级并发送第一条消息。

| 终端 | 主会话等级 | 可直接复制的提示词 | 预期分工 |
|---|---|---|---|
| 1 | High | `推进 Feature 001 用户收藏功能` | 自动选择。上下文干净、风险普通时，主会话设计和实施，独立审查员复审 |
| 2 | High | `隔离实施，推进 Feature 002 用户数据迁移` | 主会话设计，实施和复审各用一个独立会话 |
| 3 | Medium（建议） | `全部隔离，推进 Feature 003 支付系统重构` | 主会话协调，设计师、实施员和审查员分别使用独立会话 |

三种模式都由独立审查员复审。所需独立角色不可用时会报告限制，主会话不能自审。

复审发现明确的代码逻辑缺陷时，审查员说明触发条件、预期与实际行为。负责实施的一方先写回归测试，确认它在修复前因该缺陷失败，再修复并重跑同一用例和全量检查。续审时逐项核对失败与通过的实测记录。

### 收到执行单后怎么回复

三个终端的后续操作相同。在对应会话里按当前阶段回复，不用重复指定模式。

| 当前意图 | 示例回复 | 接下来会发生什么 |
|---|---|---|
| 先改设计 | `补充取消收藏失败时的回滚规则，修改执行单。` | 修订执行单，继续等待拍板 |
| 同意推荐方案 | `全部按推荐方案定稿，不指定实施方，开始实施。` | 定稿后按已选分工实施，完成验证和复审，汇报结果 |
| 选择备选方案 | `第 2 项选备选方案，其余按推荐项，定稿并由原生独立实施员实施。` | 先将决议落实到执行单正文，再实施 |
| 验收后提交 | `验收通过，更新任务状态，按需同步台账和地图，提交并推送当前分支。` | 更新项目记录，按授权提交并推送 |

**确认设计和确认验收是两个步骤。** 同意开工不会自动勾选任务、提交或推送。

### 开工前选实施方

仅主会话在本 Story 首次写代码或做实验前确认实施方，可与拍板合问，设计、咨询和只读复审不提前问。尚未确认只问一次「这次由谁实施？可指定主会话、原生独立实施员或客户端与档位，也可说不指定。」未答等待。已指定或明确「不指定」「按原规则」不重问。仅选隔离分工仍需确认。不指定沿用原分工、等级与原生调度，禁止默认外发。单批复用原选择和会话。多批一次确认默认策略和按批覆盖，复测及返工回主责批次原会话，换 Story 重置。用户改选从新指令，分工冲突或需换人先核对。选择不代替开工授权或外发许可。

例如「隔离实施」只决定分工。「原生独立实施员 Medium，开工」同时给出了实施方和开工授权。Codex 主会话也可选 Gemini 实施，Gemini 主会话可选 Codex 实施。需另有明确的外发许可并核实客户端能力。默认禁提权。经明确授权可通过项目适配器用 `--request-gate` 为本轮一个固定门禁申请客户端原生审批，续接不继承。详见[跨客户端实施与续修](./skills/task-implement/references/external-worker.md)。离线替身只覆盖脚本协议，不能证明真实客户端支持这些选项或模型会遵循提示。

### 在会话里选分工

单批的「自动选择」通常采用「主会话实施」，多批自动选择至少采用「隔离实施」。复杂并发、数据迁移、安全权限、关键公共契约、设计假设有争议或设计后上下文不足时，升级为「隔离实施」。若开始时已混入其他任务或缺失关键约束，优先采用全部隔离。

想固定分工时，直接说「主会话实施，推进 Feature 001」「隔离实施，推进 Feature 002」或「全部隔离，推进 Feature 003」。同一 Story 沿用选择，换 Story 重新判断。说「自动选择，继续当前 Story」可恢复自动分流。

指定「主会话实施」时，会话须聚焦当前 Story，决议清晰且有足够的实施空间。正常设计、修订和返工不影响判断。若检查未通过，会先停下说明原因，此时可新开会话或改用「全部隔离」。

### 开工检查与覆盖

除已选「全部隔离」外，自动和手动模式都先检查主会话实际思考等级，再判断上下文。默认精确要求 High，XHigh 也需显式指定。已知不符时立即停止。等级不可见时，Codex CLI 可先做一次本地只读核验。仍无法确认则停下，不再查项目或派发节点。

| 想做什么 | 直接说 |
|---|---|
| 这次按其他等级检查 | 本次按 XHigh 检查，隔离实施，规划配置迁移 |
| 客户端不显示等级，收到停步提示后仍要继续 | 本次跳过等级检查，继续。 |
| 临时指定节点等级 | 隔离实施，本次实施员用同系列 High |

「本次按 XHigh 检查」改变校验目标，实际等级仍须匹配，技能不会替你切换模型。「本次跳过等级检查」只对当前请求生效，不跳过上下文、授权或质量检查。下一次请求重新检查，不从执行单、模型名或历史确认推测实际等级。

项目默认项写在根目录 `AGENTS.md`、`CLAUDE.md` 或 `GEMINI.md` 的受管块**之外**，可只设置需要的字段。

```markdown
- 任务模式：自动选择
- 主会话要求：High
- 节点模型偏好：独立设计师 High，实施员 Medium，独立审查员 High
```

前置判断只使用已注入的项目设置，未注入时可以在消息中指定目标。技能不能消除客户端加载提示词和一次回复的开销。升级时请同时刷新技能目录和受管规则。安装脚本保留块外设置。若项目配置或旧执行单使用了已停用的模式名，请改用上面的三档之一或「自动选择」。

### Codex CLI 显示 High 但模型无法确认

先在 CLI 里用 `/model` 查看或选择实际等级。若已选 High 而模型看不到，允许模型在**同一会话内**执行一次下方命令。示例假设安装在项目的 `.agents/skills/` 下。

```bash
python3 -I -B .agents/skills/task-implement/scripts/codex-effort.py
```

脚本用 `CODEX_THREAD_ID` 定位本机当前线程，核对正在进行的回合与 `turn_context.effort`。只输出等级，不写盘、不联网、不返回聊天内容。同一轮可以复用，换轮重新检查。它不读取 `config.toml` 来推断实际等级。

此兼容方式在 Codex CLI 0.177.4 验证过，依赖 Python 3 和本地会话记录，记录格式可能变化。普通终端、临时无记录会话、脚本未安装、记录不可读或无法匹配当前回合时，不能以此确认等级。脚本输出 `unknown` 时退出码为 1。必要时可在界面确认后回复「本次跳过等级检查，继续」。

**主会话实施沿用主会话等级，默认 High。** 仅「隔离实施」和「全部隔离」单独选择实施员等级，默认同系列 Medium。Codex 支持时用独立上下文和显式 `reasoning_effort="medium"`，或使用已设置 `model_reasoning_effort = "medium"` 的自定义实施员。未单独指定时可能继承主会话等级。实施员在写入前核对自己的实际等级，不能用主会话的检查结果代替。详见 [Codex 子代理配置](https://learn.chatgpt.com/docs/agent-configuration/subagents)。

三个 skill 可单独安装。各自先检查分工再继承项目红线、门禁和收口策略。无需建立地图或台账，不自动读取旧项目 `ARCHITECTURE.md`。

### 按需加载

节省上下文时保留契约、反例和验证证据。定位片段不足以判断时扩大阅读范围。两档复审都要追踪真实入口、核实依赖行为、检查失败回滚与测试有效性。缺少关键证据时先补证或升档。

- 起草时，实际写单的一方读取[设计协议与模板](./skills/task-handoff/references/handoff-template.md)。确认推荐项且正文已无条件分支时，主会话只更新执行单顶部。
- 主会话直接实施时跳过派发规则和隔离实施员协议。仅派实施员时主会话读[派发规则](./skills/task-implement/references/isolation.md)，实施员只读自己的协议。
- 轻量复审只需[审查协议](./skills/task-review-loop/references/reviewer-protocol.md)。标准档另读清单开头的步骤，按需查相关技术栈。仅单批在快照可靠、前证完整且低风险变化封闭时续审复用未变证据，每轮仍核验快照与真实增量。

### 复审前后的 Git 状态核验

在目标仓库根目录运行 `bash <task-review-loop目录>/scripts/review-state.sh`，默认只读，输出涵盖 HEAD、状态、暂存及工作区差异、未跟踪文件的指纹。主会话可加 `--tree`，通过仓外临时索引生成 Git 树对象，保留真实索引。两次须用同一模式，检查退出码和完整输出。指纹只用于发现变化，仍要审查实际差异。无 Bash 时按[手动核验](./skills/task-review-loop/references/manual-state.md)执行。

使用复制安装的项目需更新整个 skill 目录，包含 `scripts/` 和 `references/`。在本仓库可运行 `bash tests/test-review-state.sh` 检查安装后的两种模式。

## 🧠 多 Agent 头脑风暴（brainstorm）

`brainstorm` 独立于上面的任务工作流，无需等级检查，也不走执行单。直接描述问题即可：

> 头脑风暴一下：文章收藏该用本地存储还是服务端同步？
>
> 跨模型头脑风暴，opus、codex、gemini 各一个，全员 xhigh：线上偶发 502 的根因
>
> 头脑风暴一下缓存方案，让 gemini 当风险怀疑者

- **流程**：默认 3 名参与者、2 轮质疑。第 0 轮各自独立作答、互不可见，随后匿名（A/B/C）交叉质疑，最后由主会话综合。主会话不参与发言，保留分歧，不替你拍板。
- **来源**：默认使用宿主原生子代理。你要求跨模型或原生节点不够时，才调用 `codex exec`（`-s read-only`）或 `agy`（`--mode plan`），一律只读。
- **说人话即可**：模型和等级用自然语言说，如「opus 高」「两个 claude 一个 gemini」「怀疑者用 codex」「全员拉满」。开头不用管谁坐哪个位置。每次分派前都会列出阵容表供你确认，有歧义时给出选项。
- **A/B/C 是什么**：阵容表和报告里的匿名席位代号，不是角色。每个代号对应一个视角加一个模型。质疑轮里，参与者只看到代号，看不到彼此用的模型。确认阵容时可以按代号修改，如「C 换成 sonnet」。
- **等级**：全员统一，默认 High。来源不支持时，在确认阵容时让你选降档、忽略或换来源，跳过就按推荐项继续。
- **失败**：独立参与者不足 2 名时直接停下，给出修复命令（如 `codex login`、`agy login`）。修复后说「继续」，从中断的轮次接着跑，不会退化为单会话自问自答。
- **产出**：默认只在聊天中输出，说「保存」才写入 `docs/brainstorms/`。

## 🚀 安装与升级方式

### 方式 1：使用 `npx skills` 一键安装（推荐，跨工具/跨平台通用）
```bash
# 安装本仓库全部 skills
npx skills add hzjconan/fish-996

# 或仅安装单个 skill
npx skills add hzjconan/fish-996 --skill task-handoff
npx skills add hzjconan/fish-996 --skill task-implement
npx skills add hzjconan/fish-996 --skill task-review-loop
npx skills add hzjconan/fish-996 --skill task-check
npx skills add hzjconan/fish-996 --skill brainstorm
```

### 方式 2：Antigravity 原生 `skills.json` 零拷贝引用（`git pull` 即全局更新）
本地 clone 本仓库后，在全局 `~/.gemini/config/skills.json` 或单个项目的 `.agents/skills.json` 中加入：
```json
{
  "entries": [
    {
      "path": "~/workspace/fish-996/skills",
      "include_only": ["task-handoff", "task-implement", "task-review-loop", "task-check", "brainstorm"]
    }
  ]
}
```

### 方式 3：使用本地安装脚本（软链或拷贝，支持 macOS / Linux / Git Bash & WSL）
```bash
# 查看可安装技能
./scripts/install-skills.sh --list

# 软链安装到 Antigravity 全局（支持 agy-global / agy-project / claude-global / claude-project / codex-global / cursor-project 或自定义路径）
./scripts/install-skills.sh --target agy-global

# 仅拷贝安装单个 skill 到指定项目
./scripts/install-skills.sh --target /path/to/repo/.agents/skills --skill task-handoff --mode copy

# 安装并把触发规则幂等追加到目标项目的 AGENTS.md（跨工具通用，免手动复制）
./scripts/install-skills.sh --target /path/to/repo/.agents/skills --with-rules /path/to/repo/AGENTS.md

# 已有项目仅原地刷新受管规则块（保留块外用户自定义配置，适配 skills.json / npx skills 用户）
./scripts/install-skills.sh --with-rules /path/to/repo/AGENTS.md --update-rules
```

> **关于 `--with-rules` 边缘匹配行为说明**：脚本现统一按“仅剥离行尾 `\r`/空白、保留行首缩进的整行匹配”校验受管标记——① 若目标文件存在损坏标记（如缺配对结束标记），将 Fail-Closed 报错退出（`exit 1`）并保持原文件零改动，不再静默 `skipped`；② 若正文仅在行内代码或缩进代码块中引用了标记示例文本，不再误判跳过，而是正常追加受管区块。

### ⚙️ 模型档位与大仓库上下文索引（均可选）
- **节点模型**：独立设计师和独立审查员默认同系列 High，隔离实施员默认同系列 Medium。用户当次指定优先于项目偏好。角色配置只作用于实际派出的节点，主会话单独按「主会话要求」检查。轻量复审仅调整检查范围。
- **可选上下文外存（大仓库降本）**：在项目中可选维护 `docs/CODEBASE_MAP.md`（≤ 250 行架构地图）与 `docs/HANDOFF_LEDGER.md`（≤ 100 行滚动台账）；老项目可显式让 Agent“初始化本项目上下文索引”按需生成，也可在项目规范文件中声明 `上下文台账：不启用` 永久关闭提示。完整可复制配置见 [`templates/AGENTS-handoff-snippet.md`](./templates/AGENTS-handoff-snippet.md)。

---
*Made with ☕ and the desire to clock out on time.*


## 可选的项目验证

从本仓运行 `bash scripts/install-skills.sh --target /path/to/repo/.agents/skills --skill task-check --mode copy`。也支持 symlink。在目标 Git 仓根审核并配置 [固定 ID 和计数](./skills/task-check/references/contract.md)，再运行 `python3 -I -B .agents/skills/task-check/scripts/task-check.py list`。按 [运行示例](./skills/task-check/SKILL.md) 获取私有证据。单批没有安装或没有清单时沿用项目原入口。多批能力要求见上文。无需全局安装、额外规则文件或更改既有分工。

### 实施、验证与返工

原生实施由原实施员自检并交回覆盖表。跨端可并排安装 task-implement 和 task-check，按[新版派发示例](skills/task-implement/references/external-worker.md#推荐使用带派发编号的新版协议)使用 `--checks`、前台或后台运行、按编号等待和核验、同会话续修及可选用量统计。受限验证由授权宿主或客户端单次审批完成。仅单批无配套清单时保留旧流程。多批跨端缺清单必须停报。两端自动测试只使用离线替身。

在本仓根运行 `python3 -I -B tests/test-loop.py`，离线自检两端终态、受限交接和原会话续接。验收表按 ID 给行为反例、同类输入与相邻路径。阻断和必须修均清零后才可通过。按[用量核查](skills/task-implement/references/external-worker.md#可选用量核查)记录获准的角色增量，缺数保持未知。

[送审条件与反馈](skills/task-implement/references/external-worker.md#送审条件)支持在定稿单中绑定子条件和实跑标记、在仓外传本次反馈、原生和跨端分开验真，并按目标复审轮统计。旧单兼容。两道公开合成题见 [入场统计](tests/fixtures/delivery/merge.md) 和 [预约恢复](tests/fixtures/delivery/retry.md)。题目本身不会发起外部调用。先用 tests/test-loop.py 离线核验缺项拒绝、诊断与复测链，再另行授权真实客户端对照。
