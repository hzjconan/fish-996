# 新增 `task-implement` 共享 Skill（隔离上下文单节点实现编排）执行单

- **状态**：已拍板定稿（待实施）
- **Git 基线**：`main` @ `0ae3aaf`
- **关键基线**：本机实测 `GNU bash 3.2.57(1)-release`、`git version 2.55.0`；`tests/test-install-skills.sh` 当前 11/11 全绿；零外部运行时依赖
- **拍板决议摘要**：1A / 2A / 3A / 4A（用户确认按推荐项施工，下篇已为无条件分支终态）

> **红线声明**
> - 严守 `fish-996` 核心原则：零外部运行时依赖、跨 CLI（Antigravity / Claude Code / Codex / Cursor）与跨平台（macOS / Linux / Windows）通用、老项目零配置向后兼容、不强制在 `AGENTS.md` 写死模型名、不削弱 `designer`/`reviewer` 的质量与安全防线。
> - 严禁改动 `skills/task-handoff/references/` 与 `skills/task-review-loop/references/` 下既有只读参考协议及历史执行单 `docs/handoffs/skills-context-optimization-handoff.md`。
> - 设计阶段仅创建本执行单；未经用户明确确认验收，不 `git commit`、不 `git push`、不勾选项目任务追踪项。

---

## 上篇：面向用户决策

### 1. 任务目标与选择理由
- **本次任务**：在 `skills/task-implement/` 下新增第 3 个独立共享 Skill `task-implement`（主会话编排 `SKILL.md` + 独立实施员精简协议 `references/implementer-protocol.md`），并与既有 `task-handoff`、`task-review-loop`、安装脚本、规则模板、回归测试及 `README.md` 完成无缝且向后兼容的衔接。
- **选择理由**：用户已定题并确认核心方向（单节点 `implementer` 专注省 token + 引入主会话直出阈值）。前置依赖已核验：既有 2 个 Skill 已完成上下文拆分（`task-handoff/SKILL.md` 83 行、`task-review-loop/SKILL.md` 86 行、`reviewer-protocol.md` 55 行），`scripts/install-skills.sh` 的 `list_available_skills()` 已支持自动发现 `skills/*/SKILL.md`；当前全链路仅剩“实现阶段”仍在主会话执行，存在前期讨论/外部审稿上下文在施工及复审返工中产生 $O(N^2)$ 复利消耗与旧方案残影污染的唯一短板。
- **摸底关键发现**：
  1. **共享工作区并发写与 `kill` 删工作区陷阱**：在 Antigravity `swarm` 等多节点工具中，`workspace="share"` / `"branch"` 会复制工作区并在 `kill` 时永久删除该副本，且缺失未跟踪本地环境（`.venv` / `node_modules` / `.env`）。因此单节点 `implementer` **必须**使用 `workspace="inherit"`，并通过**主会话总控 + 严格串行写/读互斥**确保 `@implementer` 与 `@reviewer` 绝不并发运行。
  2. **共享留言板越权直连风险**：`swarm` 节点共享同一留言板，若 `@implementer` 复审返工后直接 `@reviewer` 而绕过 `@coordinator`，将跳过 `T_CUR` 快照重算并破坏只读防篡改边界。必须在 `implementer-protocol.md` 中硬性规定 `@implementer` 仅向 `@coordinator` 汇报、严禁直连 `@reviewer` 或私自派生子节点。
  3. **受管规则块契约强绑定**：`tests/test-install-skills.sh:33-47` 强制断言 `scripts/install-skills.sh` 与 `templates/AGENTS-handoff-snippet.md` 的受管规则块逐字节一致，且 `<!-- fish-996:task-handoff-rules:begin/end -->` marker 名称必须保持不变才能让老项目 `--update-rules` 原地无痛升级。

### 2. 待用户拍板的决策清单

1. **`implementer` 默认模型档位策略（同系列防漂移 + 省 token 与返工率权衡）**
   - **1A（推荐）**：**同系列 `Medium` 封顶（不升档）**——沿用 `用户本次指定 > 项目规范指定 > 默认策略`；主会话为 `High`/`XHigh` 时自动降档至同系列 `*-medium`（若该系列无 `medium` 则保持继承）；主会话本身已是 `Medium`/`Low` 时直接继承主会话模型（不传 `model`，避免反向升档）。如需更经济子系列或 `Low` 档，由用户口头指定或在项目 `AGENTS.md` 按需声明（纯可选，严禁凭猜测跨系列漂移）。*理由：在零歧义执行单下兼顾显著降本与低返工率（避免 `Low` 出错多跑 1 轮 `High` 档 `reviewer` 反亏）。*
   - **1B**：**默认同系列 `Low` 档封顶（极致省 token）**——主会话为 `High`/`XHigh`/`Medium` 时均默认降档至同系列 `*-low`（无 `low` 回退 `medium`/继承）。*权衡：单轮思考 token 更省，但多文件边界或复杂返工易触发额外复审轮次。差量：若选 1B，需将下篇 §5.2（派发选型规则）、§5.5（`AGENTS-handoff-snippet.md` 模型偏好注释）与 §5.6（`README.md` 模型档位说明）中的默认档位由“同系列 `Medium` 封顶”改为“同系列 `Low` 封顶”。*
2. **`task-implement` 与 `task-review-loop` 的协作拓扑与回收时机**
   - **2A（推荐）**：**主会话总控（Hub-and-Spoke）+ `@implementer` 休眠承接复审返工 + 闭环结束统一回收**——首轮实现交接后不立即 `kill` `@implementer`（`waiting` 零消耗），由主会话算 `T_CUR` 派发 `@reviewer`；严禁两者并发；复审出现阻断项时主会话定向唤醒 `@implementer` 修复并重跑全量门禁，再重算 `T_CUR` 唤醒 `@reviewer`；闭环终止后统一 `kill` `@reviewer` 与 `@implementer`。无续聊 CLI（一次性子代理）按返工规模分流：≤ 2 处局部小修且主会话干净由主会话直修，≥ 3 处或主会话已脏新派一次性 `implementer` 子代理。
   - **2B**：**首轮交接后即回收 `@implementer`，复审返工一律回主会话直修**——生命周期最简单，但 Round 2–5 返工仍会在主会话触发上下文膨胀与旧方案污染。*差量：若选 2B，需对下篇 §5.2（第 3–4 步改为交接核验后立刻 `kill` `@implementer` 并移除休眠返工/无续聊分流条款）、§5.3（移除复审返工模式节）与 §5.4（`task-review-loop/SKILL.md` 第 2–3 步及终止条件移除休眠 `@implementer` 衔接）。*
3. **主会话直出阈值口径（平衡冷启动开销与隔离收益）**
   - **3A（推荐）**：**严格 4 条件全满足才主会话直出（倾向隔离保护）**——仅当同时满足 ① 主会话上下文干净（无多轮设计讨论/外部审稿原文/跨任务包袱）、② 预计改动 ≤ 2 个文件且无跨模块联动/无多步定稿执行单、③ 主会话已在目标实现档位（无需从 `High`/`XHigh` 降档且未指定其他模型）、④ 用户未显式要求隔离实现时，走主会话直出；任一不满足即派发隔离单节点 `implementer`（无隔离写权限子代理的 CLI 自动降级直出并注明）。
   - **3B**：**宽松直出阈值（≤ 3 个文件且未经历外部审稿/多轮修订即可直出）**——减少简单执行单的一次冷启动开销，但刚经历 `task-handoff` 的主会话继续施工+复审返工时上下文增长更快。*差量：若选 3B，需将下篇 §5.2（第 1 步主会话直出条件）中条件 ② 放宽为“预计改动 ≤ 3 个文件且未经历外部审稿/多轮修订/跨任务长对话”。*
4. **是否将 `task-implement` 纳入 `install-skills.sh --with-rules` 受管规则块**
   - **4A（推荐）**：**纳入受管规则块（保留既有 marker，带未安装兜底文案）**——保持 `<!-- fish-996:task-handoff-rules:begin/end -->` 标记名称不变，新增一条规则（`定稿后隔离实现：优先使用 task-implement skill...，未安装该 skill 时由主会话直接实现`），并同步更新 `scripts/install-skills.sh` 与 `templates/AGENTS-handoff-snippet.md` 保持逐字节一致。老项目不跑 `--update-rules` 零影响，跑 `--update-rules` 原地刷新且未装 `task-implement` 时自然降级。
   - **4B**：**不改受管规则块，仅在 `README.md` 与模板注释区做可选说明**——老项目 `--update-rules` 输出零变动，但一键安装全套 3 个 skill 的新项目缺少 `task-implement` 自动触发规则。*差量：若选 4B，下篇 §4.1 移除对 `scripts/install-skills.sh` 受管规则块正文的修改（仅留 usage 示例），§5.5 受管规则块维持 2 条不变，§6 省略更新 `print_managed_rules_block` 步骤，§7.1 T4 不再断言受管块包含 `task-implement`。*

---

## 下篇：面向实施方的零歧义施工图

### 3. 现状锚点与跨平台/跨工具陷阱预警

#### 3.1 现有代码锚点
| 模块/符号 | 精确位置 | 职责与复用/约束说明 |
| :--- | :--- | :--- |
| `task-handoff` 定稿后交接与模型策略 | `skills/task-handoff/SKILL.md:26,40-55` | 第 26 行声明默认同系列 `High`；第 54 行写“定稿落盘后（或取消时）立刻 `kill` `designer`，核验 `git status` 后由主会话施工”，需微调为优先衔接 `task-implement`（未安装时回退主会话）。当前共 83 行（上限 ≤ 160 行）。 |
| 执行单状态枚举与偏差止损条款 | `skills/task-handoff/references/handoff-template.md:8-15,108-120` | 顶部状态 `待用户审阅拍板` / `已拍板定稿（待实施）`；§9 固定 5 条偏差止损规则；末尾 `复审闭环记录` 留空区由 `task-review-loop` 追加。**本次只读复用，严禁修改**。 |
| `task-review-loop` 编排与回收 | `skills/task-review-loop/SKILL.md:22-24,45-86` | 第 22 行零提前收口红线；第 33–43 行仓外临时索引 `T_CUR` 与纯只读指纹降级；第 45–59 行 3 级审查员派发；第 61–79 行修复循环与终止回收；第 81–86 行落盘汇报。当前共 86 行（上限 ≤ 160 行）。 |
| 独立只读审查员协议（对偶范本） | `skills/task-review-loop/references/reviewer-protocol.md:1-55` | 独立节点精简协议范本（55 行），与 `checklists.md`（69 行）**本次均严禁修改**。 |
| `list_available_skills()` | `scripts/install-skills.sh:61-68` | 自动扫描 `$SKILLS_SRC/*/SKILL.md` 并输出目录名；新增 `skills/task-implement/SKILL.md` 后 `--list` 与默认全量安装自动生效，无需硬编码列表。 |
| `print_managed_rules_block()` 与 marker | `scripts/install-skills.sh:82-96,264-265` | 输出受管规则块（marker `<!-- fish-996:task-handoff-rules:begin/end -->` 严禁改名）；支持 CRLF 风格保真与 `--update-rules` 原地替换。 |
| 项目接入模板受管块与模型注释 | `templates/AGENTS-handoff-snippet.md:3-12,28-30` | 第 6–12 行受管规则块必须与 `scripts/install-skills.sh:88-94` **逐字节一致**；第 28–30 行为受管块外模型偏好可选注释。 |
| 安装脚本跨平台回归测试 | `tests/test-install-skills.sh:33-63,96-106` | T1 逐字节校对受管块一致性；T2/T4 验证全量安装软链与 `--update-rules` 刷新；使用 POSIX `ls -l`、`git hash-object` 与 Bash 3.2 语法。当前 11/11 通过。 |
| 仓库主说明文档 | `README.md:16-24,27-48,70-72` | 技能清单表、零配置兼容声明、`npx skills` / `skills.json` / `install-skills.sh` 示例与默认模型策略说明。 |

#### 3.2 环境与跨工具/跨平台陷阱预警
- **共享工作区写/读并发竞争与 `kill` 删工作区陷阱**：Antigravity `swarm` 的 `workspace="share"` / `"branch"` 在 `kill` 时会永久删除独立副本且缺少本地未跟踪依赖环境 → `implementer` **必须**使用 `workspace="inherit"`；同时主会话必须保证**严格串行互斥**（同一时刻最多只有 1 个工作节点处于 `working` 状态：`@implementer` 施工时主会话不改文件、不唤醒 `@reviewer`；`@reviewer` 审查时 `@implementer` 保持 `waiting`）。
- **共享留言板绕过总控陷阱**：`swarm` 留言板对所有节点可见，若 `@implementer` 直接 `@reviewer` 汇报修复，会绕过主会话的 `T_CUR` 重算与越界核验 → `implementer-protocol.md` 必须严禁直连 `@reviewer` 及私自派生子节点，所有 `[done]` / `[blocked]` 仅回报 `@coordinator`。
- **破坏性 Git 命令与提前收口污染**：隔离实施员遇到失败或停工时可能误跑 `git checkout -- .` / `git reset --hard` / `git clean -fd` 破坏现场，或误跑 `git commit` / 勾选 `tasks.md` / 改写 `HANDOFF_LEDGER.md` → 协议层硬性禁止，且主会话收件时必须核对 `HEAD` 未推进（若为无初始提交新仓则核对仍无提交）及 `git status` 未触碰越界/台账文件。
- **Shell 与测试脚本跨平台陷阱**（本机实测 `GNU bash 3.2.57`、`git 2.55.0`）：`scripts/install-skills.sh` 与 `tests/test-install-skills.sh` 严禁使用 Bash 4+ 特性、`sed -i`、`stat -c/-f` 或 `awk -v` 传多行字符串；无 `rg` 环境遵循 `CLI 原生只读工具 > rg > git grep > grep -rnE / Select-String` 降级链。
- **沙盒 `.git/objects` 只读兜底**：当工作区处于 `.git/objects` 只读沙盒（见历史复审记录 `docs/handoffs/skills-context-optimization-handoff.md:512`），`task-implement` 自身不运行 `git add` / `git write-tree`（快照计算仅由主会话在 `task-review-loop` 中执行且自带纯只读指纹降级），天然免受 `.git/objects` 只读影响。

---

### 4. 改动范围表与明确不做清单（Non-Goals）

#### 4.1 文件改动表
| 文件路径 | 操作 | 精确职责 |
| :--- | :--- | :--- |
| `skills/task-implement/SKILL.md` | 新增 | `task-implement` 主会话编排规范（≤ 160 行，目标 95–120 行）：第 0 步上下文发现、第 1 步定稿守卫与主会话直出阈值、第 2 步单节点派发与同系列 `Medium` 封顶选型、第 3 步收件核验/偏差止损与衔接 `task-review-loop`、第 4 步统一回收与无续聊 CLI 降级及汇报格式。 |
| `skills/task-implement/references/implementer-protocol.md` | 新增 | 独立实施员唯一权威执行协议（目标 55–70 行，≤ 90 行）：供隔离 `implementer` 节点加载（不读 `SKILL.md`），覆盖只改范围表与零提前收口/零破坏性 Git 红线、执行单必读/跳过边界、自底向上施工与全量门禁要求、复审返工模式、5 条偏差止损 `[blocked]` 格式与 `[done]` 交接回传格式。 |
| `skills/task-handoff/SKILL.md` | 微调 | 仅调整第 54 行定稿后交接文案：明确已安装 `task-implement` 时按其直出阈值/隔离单节点编排施工，未安装时保持主会话施工（总行数 ≤ 160 行）。 |
| `skills/task-review-loop/SKILL.md` | 微调 | 在第 2 步、第 3 步、终止条件与第 5 步汇报处补充与休眠 `@implementer` 的串行互斥、定向唤醒返工、无续聊 CLI 降级分流、闭环结束统一回收及实现通道披露（总行数 ≤ 160 行）。 |
| `templates/AGENTS-handoff-snippet.md` | 修改 | 更新接入说明为 3 个 skill；在受管规则块内新增 `task-implement` 触发规则（保留原 marker 名称与未安装兜底文案）；在受管块外更新节点模型偏好可选注释示例以覆盖 `implementer`。 |
| `scripts/install-skills.sh` | 修改 | 同步更新 `print_managed_rules_block()` 与 `templates/AGENTS-handoff-snippet.md` 逐字节一致；在 `usage()` 示例中补充 `--skill task-implement` 用法（不改动 CLI 参数语义、marker 名称与 Fail-Closed/CRLF 逻辑）。 |
| `tests/test-install-skills.sh` | 修改 | 在 T2/T4 增加 `task-implement` 软链与受管规则块刷新断言；新增 T12 验证 `--list` 输出 3 个 skill 及单独安装 `--skill task-implement`（`symlink` 与 `copy` 双模式，验证 `references/implementer-protocol.md` 完整且不安装其他 skill）。 |
| `README.md` | 修改 | 技能清单表新增 `task-implement` 行；更新 3 skill 任意独立安装兼容说明；更新 `npx skills`、`skills.json` 示例与默认模型档位说明。 |

#### 4.2 明确不做清单（Non-Goals）
- 严禁引入多节点并行写代码、分片合并（`workspace="share"`/`"branch"`）或 git worktree 编排。
- 严禁修改 `skills/task-handoff/references/` 下的全部 4 个文件（`handoff-template.md`、`orchestration.md`、`context-templates.md`、`bootstrap-migration.md`）。
- 严禁修改 `skills/task-review-loop/references/reviewer-protocol.md` 与 `skills/task-review-loop/references/checklists.md`。
- 严禁修改历史执行单 `docs/handoffs/skills-context-optimization-handoff.md`。
- 严禁修改 `<!-- fish-996:task-handoff-rules:begin -->` / `<!-- fish-996:task-handoff-rules:end -->` 标记名称。
- 严禁引入任何外部运行时依赖（Python / Node / jq / rg / ctags 等）。

---

### 5. 精确文档结构与行为契约

#### 5.1 三 Skill 组合与向后兼容矩阵（必须全部满足）
| 安装/使用场景 | 预期行为 |
| :--- | :--- |
| 仅装 `task-handoff` | 行为与升级前完全一致；定稿后 `kill` `designer` 并由主会话施工。 |
| 仅装 `task-implement` | 可脱离执行单独立使用（基于用户任务或任意 spec）；首轮实现完成并核验后**立刻 `kill` `implementer`** 并向用户汇报（注明未运行独立复审闭环）。 |
| 仅装 `task-review-loop` | 行为与升级前完全一致；主会话直写并执行独立复审闭环。 |
| 老项目 2-skill（`task-handoff` + `task-review-loop`） | 零配置向后兼容；即使执行 `--update-rules`，新规则带“未安装该 skill 时由主会话直接实现”兜底，不卡死、不报错。 |
| 全套 3-skill（支持续聊 CLI，如 Antigravity `swarm`） | `designer` (`High`) → 主会话定稿并 `kill` `designer` → `implementer` (`Medium` 封顶，`workspace="inherit"`) → 休眠留驻 → 主会话算 `T_CUR` 派 `reviewer` (`High`) → 阻断项由主会话定向唤醒 `implementer` 修复 → 闭环结束统一 `kill` `reviewer` + `implementer` → Step 5 收口汇报。 |
| 无续聊 CLI（一次性隔离写权限子代理，如 Claude Code / Codex / Cursor） | 首轮实现派发一次性隔离 `implementer`（完成即退出）；复审返工按规模分流：≤ 2 处局部修复且主会话干净时由主会话直修，≥ 3 处或主会话已脏时新派一次性 `implementer` 子代理。 |
| 单会话 CLI（无隔离写权限子代理） | 自动降级为主会话直出，并在最终汇报中明文注明降级原因。 |

#### 5.2 `skills/task-implement/SKILL.md` 契约（总行数 ≤ 160 行）
- **YAML Frontmatter**：
  - `name: task-implement`
  - `description`（英文精简，对齐既有双 skill 风格）：清晰覆盖触发场景——实施已定稿任务执行单、在隔离单节点 `implementer` 上下文中完成中等以上代码改动以节省 token、或执行外部评审返工并衔接 `task-review-loop`（支持有/无执行单独立使用）。
- **必须包含的 5 个核心章节（禁止把实施员细节堆进本文件）**：
  1. **第 0 步：项目上下文发现（零配置可用，有约定优先继承）**：只读检查根目录 `AGENTS.md` / `CLAUDE.md` / `GEMINI.md`，继承项目红线、验收门禁命令、收口策略（确认验收前严禁 commit/push/勾选任务/改 `HANDOFF_LEDGER.md`）、可选 `CODEBASE_MAP.md`（只认规范声明路径与默认 `docs/CODEBASE_MAP.md`，禁自动读 `ARCHITECTURE.md`）与 `HANDOFF_LEDGER.md`、以及可选 `implementer` 模型偏好（纯可选，默认同系列 `Medium` 封顶）。
  2. **第 1 步：开工前守卫与主会话直出阈值**：
     - **定稿守卫**：若存在目标执行单，必查顶部状态为 `已拍板定稿（待实施）`（或用户已明确口头同意开工）；若仍为 `待用户审阅拍板` 且未获同意，**立即停步请用户确认定稿**，严禁偷跑写代码。
     - **记录起始基线**：开工前记录当前 `BASE_HEAD`（无初始提交的新仓记为 `UNBORN`），用于收件核验未擅自 commit。
     - **主会话直出阈值（须同时满足全部 4 条件，否则派发隔离单节点 `implementer`；用户显式指定直出或隔离时优先服从用户）**：
       1. **主会话上下文干净**：未经历多轮设计讨论、大段外部审稿原文粘贴或前序无关任务积累；
       2. **改动极小**：预计改动 ≤ 2 个文件、无跨模块联动且无多步定稿执行单；
       3. **无需降档/换模**：主会话已在目标实现档位（未处于需降档的 `High`/`XHigh`，且用户/项目规范未另行指定其他模型）；
       4. **用户未显式要求隔离实现**。
  3. **第 2 步：派发单节点 `implementer` 与同系列防漂移选型（3 级优先级）**：
     - **首选 · 精确模型单节点工具（如 Antigravity `swarm`）**：
       - **选型优先级**：`用户本次指定 > 项目规范指定 > 默认同系列 Medium 封顶（不升档）`（主会话为 `High`/`XHigh` 时自动降档至同系列 `*-medium`，无 `medium` 则保持继承；主会话已是 `Medium`/`Low` 时直接继承当前模型不传 `model`）。严禁凭猜测跨系列选型；需显式指定 `model` 时须先调用 `swarm(action="models")` 核实精确模型名；无法确认当前系列时先不传 `model` 拉起并 `status` 核实，若为 `High`/`XHigh` 再在空闲/合适时机切同系列 `*-medium`。
       - **节点参数**：仅拉起 **1 个**节点，必须使用 `workspace="inherit"`（严禁 `share`/`branch`），命名 `implementer`（外部评审返工若需隔离命名为 `implementer-v2`）。
       - **并发互斥红线**：`@implementer` 运行期间主会话严禁修改仓库文件，且严禁与 `@reviewer` 并发运行。
     - **降级 1 · 独立写权限子代理（无精确模型单节点工具时，如 Claude Code / Codex / Cursor）**：派发 1 个隔离上下文子代理执行 `implementer-protocol.md`；不传跨系列粗粒度别名，按工具继承或用户指定模型；任务结束自动退出。
     - **降级 2 · 主会话直出（满足直出阈值或无隔离写权限子代理）**：由主会话按定稿执行单与偏差止损规则直接施工，并在汇报中注明通道与原因。
     - **发给实施员的 `brief` 必须明文包含 4 项（实施员严禁读取本 `SKILL.md`）**：
       1. 同目录 `references/implementer-protocol.md` 的实际文件路径，要求严格按该协议执行；
       2. 目标定稿执行单路径（或明确任务需求、允许修改文件范围、验收门禁命令与外部评审原文）；
       3. 从项目规范继承的全部项目红线、已发现的 `CODEBASE_MAP.md` 路径（若有）及零提前收口/零破坏性 Git 红线；
       4. 汇报规则：仅向 `@coordinator` 回报（完成发 `[done]`、触发偏差止损发 `[blocked]`），严禁直连 `@reviewer` 或私自派生子节点。
  4. **第 3 步：收件核验、偏差止损处置与衔接 `task-review-loop`**：
     - **收到 `[blocked]`**：保持 `@implementer` 休眠（不立即 `kill`），核对现场 `git status`，立即向用户汇报触发条款、证据与备选方案；获用户放行后将裁决传回 `@implementer` 续做，若取消或改设计则先 `kill` `@implementer`。
     - **收到 `[done]`**：主会话核验 3 项——① `HEAD` 仍等于 `BASE_HEAD`（无擅自 commit/push/切分支）；② `git -c core.quotePath=false status --porcelain -uall` 与 `git diff --stat` 在改动范围内、无越界文件、未改 `HANDOFF_LEDGER.md`、未提前勾选任务追踪项、无残留临时文件；③ 回传的全量门禁输出为最终代码实测且无遗漏。核验发现违规则直接唤醒 `@implementer` 修正。
     - **衔接 `task-review-loop`**：
       - 若项目/环境已启用 `task-review-loop`：**暂不 `kill` `@implementer`**（保持 `waiting` 休眠零消耗），由主会话计算 `T_CUR` 进入 `task-review-loop`；复审出现阻断项时，主会话仅向 `@implementer` 发出精简返工指令（共享留言板直接引用审查员消息 `#<seq>` 与处置要点，避免重复粘贴全文），`@implementer` 修复并重跑全量门禁报回 `@coordinator` 后，再由主会话重算 `T_CUR` 唤醒 `@reviewer`；
       - 无续聊 CLI 返工分流：≤ 2 处局部修复且主会话干净由主会话直修；≥ 3 处修复或主会话已脏时新派发一次性隔离 `implementer`（如 `implementer-fix-r1`）；
       - 若未安装 `task-review-loop`（或用户明确跳过复审）：收件核验通过后**立刻 `kill` `@implementer`**，执行汇报前终检并直接向用户汇报。
  5. **第 4 步：统一回收与汇报口径**：
     - 无论因复审闭环结束（一致通过/僵局交裁/达 5 轮上限）、跳过复审还是任务取消，结束时**必须立刻 `kill` `@implementer`**（若存在休眠中的 `@reviewer` 一并回收），避免泄漏空置节点。
     - 最终汇报（由 `task-review-loop` 第 5 步或本 skill 单独汇报时）必须明文标注：**实现通道**（隔离单节点 `implementer` / 独立子代理 / 主会话直出及触发原因）、**精确模型名与思考等级**、**实际改动清单**与**最终全量门禁实测证据**（标注尚未 commit）。

#### 5.3 `skills/task-implement/references/implementer-protocol.md` 契约（目标 55–70 行，≤ 90 行）
本协议为独立实施员的唯一权威执行标准（实施员不得再读 `skills/task-implement/SKILL.md`），必须包含以下 6 节：
1. **核心红线与单节点纪律**：
   - 严格遵守 `brief` 继承的全部项目红线与执行单不做清单（Non-Goals），严禁顺手重构范围外文件；
   - **零提前收口**：严禁 `git commit`、`git push`、`git tag`、切分支、勾选任务追踪项（`tasks.md` 等）、修改 `HANDOFF_LEDGER.md` 或写入执行单末尾 `复审闭环记录`；
   - **零破坏性 Git 命令**：严禁运行 `git reset --hard`、`git checkout -- .`、`git clean -fd` 等销毁工作区命令；
   - **零越权通信与单节点约束**：所有汇报只发 `@coordinator`，严禁直接 `@reviewer`，严禁私自调用 `swarm` / 子代理派生新节点，严禁运行 `git add` / `git write-tree` 干扰主会话快照。
2. **执行单读取边界与低上下文读法**：
   - 有定稿执行单时，必读顶部元信息、拍板决议摘要、红线声明与下篇施工图（现状锚点、改动范围表、不做清单、精确契约、施工步骤、测试矩阵与门禁、附加产出、偏差止损）；可跳过纯痛点背景叙述与文末 Q&A 附录；
   - 改代码前必须亲自读取目标文件受影响片段核实真实上下文，禁止凭执行单行号盲改；跨模块检索遵循三端降级链（`CLI 原生只读工具 > rg > git grep > grep -rnE / Select-String`）；`CODEBASE_MAP.md` 仅作冷启动入口线索。
3. **自底向上原子化施工与全量门禁验证**：
   - 严格按执行单步骤自底向上实现，每步运行最小验证命令；
   - 全部改动（含新增/更新测试与改动表要求的附加文档）完成后，基于**最终代码**完整执行验收门禁命令（测试、lint、类型检查、只读基线校验等），最后任何一次编辑后必须重跑受影响与全量门禁；
   - 汇报前自查 `git -c core.quotePath=false status --porcelain -uall` 与 `git diff --stat`，清理自建临时文件与调试打印。
4. **复审返工模式（承接 `task-review-loop` 唤醒）**：
   - 收到 `@coordinator` 转发的复审阻断项/建议时，对认同的阻断项做**根因修复 + 确定性回归测试**（严禁静默吞错、删测试或放宽断言）；
   - 对有异议的条目提供具体 `file:line`、规范条款或实测输出举证，不得静默忽略；
   - 同步清理相关文档旧表述，**重跑全量门禁通过后**再向 `@coordinator` 汇报（严禁拿未过全量门禁的半成品交接）。
5. **偏差止损规则与 `[blocked]` 上报格式**：
   - 遇以下 5 种情况**必须立即停工**（保留清晰现场，不强行绕过、不破坏工作区）：① 既定签名/契约与仓库现状冲突；② 需改改动范围表之外的文件；③ 需改写既有测试的预期断言；④ 需放宽安全/只读/隔离红线；⑤ 实测发现新的第三方库或环境阻断问题。
   - 仅内部私有变量名、局部辅助函数拆分、注释与格式可在不改契约与测试预期下自决。
   - 上报格式：`@coordinator [blocked] 触发条款 #<1-5> → 冲突/阻断事实（含 file:line 或报错原文）→ 当前已改文件清单 → 1–2 个建议处置方案`。
6. **`[done]` 统一交接回传格式**：
   - `@coordinator [done]` 后分 4 项精简输出：① 改动文件清单（含新增/修改及一句话职责，复审返工轮需附每条阻断项修复的 `file:line` 与异议证据）；② 最终全量门禁逐字命令、退出码与关键计数汇总行；③ 仓库干净度确认（`git status` 摘要、确认无临时文件、未 commit/未勾选任务/未改台账）；④ 遗留非阻断说明或建议待办（无则写“无”）。

#### 5.4 `skills/task-handoff/SKILL.md` 与 `skills/task-review-loop/SKILL.md` 微调契约
- **`skills/task-handoff/SKILL.md`**（仅改第 54 行，保持总行数 ≤ 160 行）：
  - 原文：`定稿落盘后（或取消时）立刻 kill designer，核验 git status 后由主会话施工。`
  - 改为：`定稿落盘后（或取消时）立刻 kill designer，核验 git status 后进入实现阶段（已安装 task-implement 时按其直出阈值/隔离单节点编排施工，否则由主会话施工）。`
- **`skills/task-review-loop/SKILL.md`**（微调 4 处，保持总行数 ≤ 160 行，不改 `T_CUR` 机制与 `reviewer-protocol.md`）：
  - **第 2 步（第 51 行附近）**：明确若由 `task-implement` 保留了休眠的 `@implementer`，**严禁与 `@reviewer` 并发运行**，闭环结束后一并 `kill` 回收审查节点与实施节点；
  - **第 3 步（第 63–69 行附近）**：补充返工路由——若存在休眠的 `@implementer`，主会话优先将阻断项、采纳的非阻断项及需核实点定向转发唤醒 `@implementer` 执行根因修复、补回归测试与全量门禁重跑（共享留言板直接引用审查员消息 `#<seq>`），收件核验后再进入第 4 步；无续聊 CLI 按 `task-implement` 分流（≤ 2 处小修且主会话干净由主会话直修，否则新派一次性隔离 `implementer`）；未启用 `task-implement` 或直出模式保持主会话直接修复；
  - **终止条件（第 79 行）**：明确停止时回收审查节点的同时**一并回收休眠的 `@implementer`**；外部评审返工按 `task-implement` 阈值/隔离路径完成后同样拉起 `reviewer-v2`；
  - **第 5 步汇报（第 85 行）**：在闭环汇报要素中补充“若经由 `task-implement` 隔离实现，同步注明实现通道与精确模型名/思考等级”。

#### 5.5 `scripts/install-skills.sh` 与 `templates/AGENTS-handoff-snippet.md` 契约
- **受管规则块精确内容（两文件必须逐字节一致，严禁变更 marker 名称）**：
  ```markdown
  <!-- fish-996:task-handoff-rules:begin -->
  ## 开发工作流约定（Task Handoff / Implement / Review Loop）

  - **新任务先出执行单**：收到“推进下一步”、规划任务、起草或按审稿意见修改执行单时，必须使用 `task-handoff` skill，在 `docs/handoffs/` 下起草并维护执行单；等用户审阅拍板并完成定稿后，再开始写代码。
  - **定稿后隔离实现**：执行单定稿开工（或需隔离上下文实施中等以上改动/外部评审返工）时，优先使用 `task-implement` skill 按直出阈值决定主会话直出或派发隔离单节点 `implementer` 施工（未安装该 skill 时由主会话直接实现）。
  - **验收前走独立复审闭环**：每个任务实施完成（或按外部评审返工完成）、向用户汇报验收前，必须使用 `task-review-loop` skill 执行「实现 → 独立只读复审 → 核实修复/举证异议 → 再复审」闭环（最多 5 轮）。
  - **收口策略**：在用户明确确认验收前，不得勾选任务清单，不得 `git commit`，不得 `git push`；待用户明确确认验收进入收口时，若项目启用了 `HANDOFF_LEDGER.md`（或需同步 `CODEBASE_MAP.md`），须先一并落盘更新台账与地图后再提交。
  <!-- fish-996:task-handoff-rules:end -->
  ```
- **`templates/AGENTS-handoff-snippet.md` 块外同步更新**：
  - 第 3 行：由“启用 `task-handoff` 与 `task-review-loop`”更新为“启用 `task-handoff`、`task-implement` 与 `task-review-loop`（三者可成套使用，也可任意单独安装）”；
  - 第 28–30 行：将“高思考模型偏好”扩展为“节点模型偏好（纯可选，不强制写死模型名）”，说明默认策略为 `designer`/`reviewer` 同系列 `High`（不默认升 `XHigh`）、`implementer` 同系列 `Medium` 封顶（主会话已是 `Medium`/`Low` 则直接继承），并给出按角色覆写示例注释。
- **`scripts/install-skills.sh`**：
  - 更新 `print_managed_rules_block()`（第 88–94 行）与上方受管块逐字节一致；
  - 更新 `usage()` 示例（第 54 行）涵盖 `--skill task-implement`；
  - 严禁改动 `inspect_markers()`、`detect_file_crlf()`、marker 常量及参数校验逻辑。

#### 5.6 `README.md` 与 `tests/test-install-skills.sh` 契约
- **`README.md`**：
  - 技能清单表（第 18–22 行）在 `task-handoff` 与 `task-review-loop` 之间插入 `task-implement` 行，清晰说明“定稿守卫 + 主会话直出阈值 + 隔离单节点 `implementer`（同系列 `Medium` 封顶、`workspace="inherit"`）+ 休眠承接复审返工与统一回收”；
  - 零配置兼容说明（第 23 行）改为“三个 skill 可成套使用，也可任意单独安装使用”；
  - 安装示例补充 `npx skills add hzjconan/fish-996 --skill task-implement` 与 `skills.json` `"include_only": ["task-handoff", "task-implement", "task-review-loop"]`；
  - 模型档位说明（第 71 行）补充 `implementer` 默认同系列 `Medium` 封顶（不升档）且不强制写死模型名。
- **`tests/test-install-skills.sh`**：
  - T2（第 53–54 行）补充 `[ -L "$t2_dir/skills/task-implement" ] || fail "T2: task-implement symlink missing"`；
  - T4（第 103–105 行）补充 `[ -L "$t4_dir/skills/task-implement" ]` 与 `grep -Fq "task-implement" "$t4_dir/AGENTS.md"`；
  - 新增 **T12**：验证 `./scripts/install-skills.sh --list` 精确输出全部 3 个 skill（`task-handoff`、`task-implement`、`task-review-loop`），并验证单独安装 `--skill task-implement` 在 `symlink` 与 `copy` 两种模式下均正确部署 `SKILL.md` 与 `references/implementer-protocol.md`，且目标目录**不存在** `task-handoff` 与 `task-review-loop`（证明独立安装隔离性）。

---

### 6. 原子化施工步骤（自底向上）

- **Step 1：新增 `skills/task-implement/references/implementer-protocol.md`**
  - 改动文件：`skills/task-implement/references/implementer-protocol.md`（新增）
  - 改动要点：按 §5.3 撰写精简独立实施员协议（6 节、55–70 行、≤ 90 行），逐条写实零提前收口、零破坏性 Git、严禁直连 `@reviewer`、5 条偏差止损 `[blocked]` 与 `[done]` 回传格式。
  - 最小验证命令：`wc -l skills/task-implement/references/implementer-protocol.md`（验证非空且 ≤ 90 行）
- **Step 2：新增 `skills/task-implement/SKILL.md`**
  - 改动文件：`skills/task-implement/SKILL.md`（新增）
  - 改动要点：按 §5.2 撰写主会话编排规范（≤ 160 行，目标 95–120 行），准确引用 `./references/implementer-protocol.md` 并完整覆盖第 0–4 步、直出 4 条件、同系列 `Medium` 封顶选型、串行互斥、休眠承接返工与无续聊降级分流。
  - 最小验证命令：`wc -l skills/task-implement/SKILL.md && ./scripts/install-skills.sh --list`（验证 ≤ 160 行且 `--list` 自动列出 `task-implement`）
- **Step 3：微调 `skills/task-handoff/SKILL.md` 与 `skills/task-review-loop/SKILL.md`**
  - 改动文件：`skills/task-handoff/SKILL.md`、`skills/task-review-loop/SKILL.md`
  - 改动要点：按 §5.4 做最小增量衔接微调，不触碰两个 skill 各自的 `references/` 目录；确认无残留旧表述冲突。
  - 最小验证命令：`wc -l skills/task-handoff/SKILL.md skills/task-implement/SKILL.md skills/task-review-loop/SKILL.md`（三者均 ≤ 160 行）
- **Step 4：同步受管规则块（`templates/AGENTS-handoff-snippet.md` 与 `scripts/install-skills.sh`）**
  - 改动文件：`templates/AGENTS-handoff-snippet.md`、`scripts/install-skills.sh`
  - 改动要点：按 §5.5 同步更新受管规则块（保留既有 marker 名称）、模板说明与模型偏好注释、`install-skills.sh` usage 示例。
  - 最小验证命令：`bash -n scripts/install-skills.sh && bash tests/test-install-skills.sh`（验证 T1 逐字节一致及既有 11 项全绿）
- **Step 5：扩展回归测试 `tests/test-install-skills.sh` 与更新 `README.md`**
  - 改动文件：`tests/test-install-skills.sh`、`README.md`
  - 改动要点：按 §5.6 补充 T2/T4 断言与 T12 独立安装/列表测试；更新 `README.md` 技能清单、兼容声明、安装示例与默认模型策略。
  - 最小验证命令：`bash -n tests/test-install-skills.sh && bash tests/test-install-skills.sh`（验证 `ALL 12 TESTS PASSED`）

---

### 7. 确定性测试矩阵与验收门禁

#### 7.1 测试矩阵（严禁非确定性断言）
| 目标测试文件 | 覆盖类别 | 测试场景 | 必须写死的断言底线（禁止弱断言） |
| :--- | :--- | :--- | :--- |
| `tests/test-install-skills.sh` (T1) | 契约一致 | `install-skills.sh --with-rules` 生成受管块 vs `AGENTS-handoff-snippet.md` | `cmp -s` 逐字节完全一致（含新增 `task-implement` 规则且 marker 名称未变） |
| `tests/test-install-skills.sh` (T2/T4) | 正例/升级回归 | 默认全量安装与 `--target --force --with-rules --update-rules` | 3 个 skill 软链（`task-handoff`、`task-implement`、`task-review-loop`）全部存在；`AGENTS.md` 含 `task-implement` 与 `HANDOFF_LEDGER.md` 且不含旧残影 |
| `tests/test-install-skills.sh` (T12) | 正例/独立隔离 | `--list` 输出与单独 `--skill task-implement`（`symlink` 与 `copy` 模式） | `--list` 排序输出精确等于 `task-handoff\ntask-implement\ntask-review-loop`；单独安装后 `task-implement/SKILL.md` 与 `task-implement/references/implementer-protocol.md` 存在且非空，`task-handoff` 与 `task-review-loop` 均不存在（`[ ! -e ... ] && [ ! -L ... ]`） |
| `tests/test-install-skills.sh` (T5–T9) | 边界 | CRLF 保真、行内/缩进 marker 不误判、缺尾换行、软链+`0600` 权限、`--dry-run` 零写盘 | 全部沿用既有 `cmp -s` / 逐行 `\r` / `file_hash` / POSIX 权限位强断言且全绿 |
| `tests/test-install-skills.sh` (T10–T11) | 异常反例 | 非法参数组合与 4 类损坏 marker（缺 end/缺 begin/反转/重复 begin） | 严格断言非 0 退出码、`stderr` 精确错误信息且磁盘文件哈希零变更 |
| 门禁命令 #4 | 结构与预算回归 | 3 个 `SKILL.md` 行数预算、引用文件存在性、只读基线未改动 | 3 个 `SKILL.md` 行数均 ≤ 160 行，`implementer-protocol.md` ≤ 90 行且非空；所有 `references/*.md` 引用目标存在；禁改目录 `git diff` 为空 |

#### 7.2 完整自动化门禁命令清单
```bash
# 1. Shell 语法检查（Bash 3.2 兼容）
bash -n scripts/install-skills.sh && bash -n tests/test-install-skills.sh

# 2. 确定性脚本回归与模板逐字节一致性测试（须输出 ALL 12 TESTS PASSED）
bash tests/test-install-skills.sh

# 3. CLI 列表冒烟校验（须列出全部 3 个 skill）
./scripts/install-skills.sh --list

# 4. 三 Skill 行数上限、协议非空与禁改文件只读校验
awk 'END{ if (NR > 160) { print "FAIL: " FILENAME " has " NR " lines (>160)"; exit 1 } else print "OK: " FILENAME " (" NR " lines)" }' skills/task-handoff/SKILL.md
awk 'END{ if (NR > 160) { print "FAIL: " FILENAME " has " NR " lines (>160)"; exit 1 } else print "OK: " FILENAME " (" NR " lines)" }' skills/task-implement/SKILL.md
awk 'END{ if (NR > 160) { print "FAIL: " FILENAME " has " NR " lines (>160)"; exit 1 } else print "OK: " FILENAME " (" NR " lines)" }' skills/task-review-loop/SKILL.md
awk 'END{ if (NR == 0 || NR > 90) { print "FAIL: " FILENAME " has " NR " lines"; exit 1 } else print "OK: " FILENAME " (" NR " lines)" }' skills/task-implement/references/implementer-protocol.md
git diff --exit-code -- skills/task-handoff/references skills/task-review-loop/references docs/handoffs/skills-context-optimization-handoff.md

# 5. 仓库状态与只读基线校验（确认未提前 commit、无残留临时文件）
git -c core.quotePath=false status --porcelain -uall
```

> **可选人工/实机冒烟建议（非自动化门禁必跑项）**：合入前或后续按需可在临时沙盒仓对 `task-implement` → `task-review-loop` 执行 1 次真实隔离派发冒烟（验证 `Medium` 封顶降档、休眠承接 Round 2 返工、以及闭环后统一回收），**不作为本次自动化门禁或 `reviewer` 阻断条件**。

---

### 8. 项目附加产出要求
- 同步更新 `README.md`（见 §4.1 与 §5.6），确保所有表格、安装命令、兼容声明与默认模型策略与新增第 3 个 skill 完全一致。
- 本仓库未启用 `CODEBASE_MAP.md` 与 `HANDOFF_LEDGER.md`，无需创建或更新。

---

### 9. 实施方偏差止损规则（固定条款）
- **可自决微调**：文档措辞精炼度、内部局部表述排版、测试临时目录命名与局部辅助函数拆分（不改变对外契约、marker 名称、行数上限与测试强断言预期）。
- **必须立即停工上报（严禁擅自绕过）**：
  1. 发现既定签名/契约/规则与仓库现状冲突；
  2. 需要修改文件改动表（§4.1）之外的文件；
  3. 需要改写既有测试（T1–T11）的预期断言或放宽校验；
  4. 需要放宽安全、只读或隔离红线（如改用 `workspace="share"`、允许并发写/读、修改既有 `references/` 文件）；
  5. 实测发现新的跨 Shell/跨平台或工具环境阻断问题。

---

## 复审闭环记录（实施后由 task-review-loop 追加）

- **闭环结果**：Round 1 一致通过（阻断项 = 0，无未决异议）
- **审查通道与模型**：单节点只读 `reviewer` · **Gemini 4 Neon (High)**（`gemini-4-neon-high`，已回收）
- **实现通道与模型**：主会话直出（本次任务本身在新建 `task-implement` 前执行）· **Gemini 4 Neon (Medium)**
- **快照与零修改核验**：沙盒 `.git/objects` 只读，自动回退纯只读指纹；送审前后 `DIFF_HASH`（`e46f7c3d6f4e3870b90a19985f107c18d45745e8`）、`CACHED_HASH`（`e69de29bb2d1d6434b8b29ae775ad8c2e48c5391`）及 3 个未跟踪文件 `git hash-object` 逐字节一致，确认零修改。
- **Round 1 结论与处置**：
  - **阻断项**：0 项。
  - **非阻断建议（留待后续微调，未改本次已审代码）**：
    1. `skills/task-implement/SKILL.md:30,64`：起始基线除 `BASE_HEAD` 外可补充核对 `BASE_REF`（如 `git symbolic-ref --short HEAD`），以捕获同一提交上误切分支的情况；
    2. `tests/test-install-skills.sh:100-107`：T4 夹具可一并替换 `task-implement` 为占位符，使第 107 行具备独立于 T1+T3 的非空区分力。
- **最终验收门禁实测证据**：
  - `bash -n scripts/install-skills.sh && bash -n tests/test-install-skills.sh` → 退出码 0
  - `bash tests/test-install-skills.sh` → `ALL 12 TESTS PASSED`（T1–T12 全部实跑通过，无 skip/xfail）
  - `./scripts/install-skills.sh --list` → `task-handoff` / `task-implement` / `task-review-loop`
  - 行数上限与协议非空：`skills/task-handoff/SKILL.md`（83 行 ≤ 160）、`skills/task-implement/SKILL.md`（76 行 ≤ 160）、`skills/task-review-loop/SKILL.md`（86 行 ≤ 160）、`skills/task-implement/references/implementer-protocol.md`（52 行 ≤ 90）
  - 禁改只读基线：`git diff --exit-code -- skills/task-handoff/references skills/task-review-loop/references docs/handoffs/skills-context-optimization-handoff.md` → 退出码 0
- **收口状态**：尚未 `git commit` / `git push`；本仓库未启用 `HANDOFF_LEDGER.md` / `CODEBASE_MAP.md`，待用户确认验收后即可提交。
