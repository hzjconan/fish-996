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

推荐让旗舰模型读实际代码、定接口和验收条件，用已授权的低成本原生实施员执行，最后由独立旗舰模型查漏。主会话直接调度。一个可验收成果一份施工单，批内步骤、门禁、返工都不另开单。

1. **设计**　让 task-handoff 给出[施工单](skills/task-handoff/references/handoff-template.md)。把关键入口、归属、状态变化和错误反例写进当前批次。实施人能按顺序动手，无需重新做架构选择。默认隔离实施。只有微小、低风险、范围封闭且不改共享契约的单批，才可自动选择主会话实施。起步上下文混杂或不足时，设计也隔离。
2. **实施**　同一 Story 首次实施或实验前确认实施方，已指定或明确不指定就不再问。定稿后另核对开工授权，按[实施员协议](skills/task-implement/references/implementer-protocol.md)先测后改。跨模块确有独立交付时才[按批交接](skills/task-implement/references/batches.md)。每批新上下文，串行写，批内返工回原人。只传当批切片与直接前置的已核验结果。高风险在错误会向下游传播前安排独立检查点，用户暂停点另计。
3. **验证**　实施员自己诊断失败。主会话核对已有证据，按改动补跑受影响项。默认整单同版全量，正式首审必须实跑。项目可沿用原命令，或选装 [task-check](skills/task-check/SKILL.md)。原生中间自检的普通运行可用 `reuse ID RUN` 查中间证据，跨版本和父子覆盖需明确审查[输入范围和计数](skills/task-check/references/contract.md)。仅新原生低风险局部返工续审，项目已评审选用且完成影子对照的封闭测试才可用 [review ID RUN](skills/task-check/references/contract.md#低风险返工续审) 核单项候选，逐项核原日志与验收覆盖。受限执行、发版及旧派发仍须实跑。
4. **复审**　[独立审查员](skills/task-review-loop/references/reviewer-protocol.md)先按需求反推所有入口与反例，再对照施工单、差异与实跑结果，一次交回可证实的问题和盲区。默认一人，只有两组高风险各自值得深查且责任清晰时才两人同版并行。主会话裁决，同根因一次返给原人，复测相邻路径和新引入的风险。每检查点最多两轮，正式最多五轮，连续两轮同一阻断未结也要停报。未解决的必修项不能通过。

### 试用与成本复盘

把 [画展回执的两份文件](tests/fixtures/direct) 复制到临时空目录，让低成本实施员只读其中施工单和源码完成一次修复。独审另从两个入口交叉核对同号、异号、缺字段、非终态、重复回执和输入不变。换模型或换施工单实验时用新副本、相同起点和同一验收标准。旧版 [入场统计](tests/fixtures/delivery/merge.md) 和 [预约恢复](tests/fixtures/delivery/retry.md) 用于派发兼容测试。

优先对比首次交付的实测覆盖、首轮漏报、返工引入的新问题、累计耗时和实际运行次数。获得授权后再按角色统计本轮用量和总费用，含重试、失败与复审，缺数留空。分清新增缺陷、原有漏检与需求变化。单个试题不能证明哪种档位更省。

### 可选跨端与旧任务

原生实施由主会话直接调度。新单无需派发编号或 JSON 批次块。仅已选跨客户端时按[跨端说明](skills/task-implement/references/external-worker.md)用 `--brief` 指向私有当批指令，默认预览。每次实际发送或续接都要核对许可。模型选择不授予外发或提权。

[Codex 与 Gemini 双向操作示例](https://github.com/hzjconan/fish-996/wiki/Bidirectional-worker)覆盖首次预览、获准后用 `--allow-send --run` 执行，以及用新简报和原批次的 `--resume`、`--record` 续修。换批新开会话。前台返回 `done` 后还要核验证据并独立复审。

**先检查在途任务再升级。** 已冻结的 task-batch v1、task-case 声明、旧派发和旧会话按原版本、原工作区和记录续做，保留对应技能和项目适配器（例如 `65ed351`），不改旧单或混用记录。无批次声明的旧单仍按单批。详见[旧协议](skills/task-implement/references/legacy-external.md)。旧路径的离线验收示例在本仓根执行。

```bash
python3 -I -B tests/test-batch.py Lifecycle.test_readme_single -v
python3 -I -B tests/test-batch.py Lifecycle.test_readme_multi -v
```

全套离线检查使用合成仓库和客户端替身，不连接真实服务。

```bash
set -e
for t in tests/test-*.py; do python3 -I -B "$t"; done
bash tests/test-review-state.sh
bash tests/test-install-skills.sh
```

## 🧠 多 Agent 头脑风暴（brainstorm）

`brainstorm` 独立于上面的任务工作流，无需等级检查，也不走执行单。直接描述问题即可：

> 头脑风暴一下：文章收藏该用本地存储还是服务端同步？
>
> 跨模型头脑风暴，opus、codex、gemini 各一个，全员 xhigh：线上偶发 502 的根因
>
> 头脑风暴一下缓存方案，让 gemini 当风险怀疑者

- **流程**：默认 3 名参与者、2 轮质疑。首轮后推荐一致且无未回应质疑时可提前收敛。第 0 轮各自独立作答、互不可见，随后匿名（A/B/C）交叉质疑，最后由主会话综合。主会话不参与发言，保留分歧，不替你拍板。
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

复制安装升级时先用 `--dry-run` 核对路径，再用 `--mode copy --force`。保留额外文件，同名内容有变时先在临时目录备份并打印路径，重要的自定义内容请另存。多技能逐项更新，中途失败不会自动回滚已完成项。修正原因后重试，并核对成套版本。切换成软链前自行移走真实目录。只更新规则用 `--with-rules 文件 --update-rules`。标记外的项目配置继续生效。可选角色、门禁和上下文索引见[项目模板](templates/AGENTS-handoff-snippet.md)。
