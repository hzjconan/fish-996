# 项目接入模板：`AGENTS.md` 片段

将下方片段复制到目标项目的 `AGENTS.md`（或 `CLAUDE.md` / `GEMINI.md`）中，并按项目实际情况删改占位符即可启用 `task-handoff`、`task-implement` 与 `task-review-loop`（三者可成套使用，也可任意单独安装）。

```markdown
<!-- fish-996:task-handoff-rules:begin -->
## 任务工作流

- 以下分工检查仅限主会话，先用已有信息判断。受派节点只执行自己的协议。口令「主会话复审」「独立复审」「全部隔离」「自动选择」。本次指定优先，其次同 Story 已选模式、项目「任务模式」、自动。
- 除全部隔离或用户明确「本次跳过等级检查」外，主会话实际等级须匹配本次要求、项目「主会话要求」或默认 High。仅 Codex CLI 未提供本轮实际等级时，先运行一次 `python3 -I -B .agents/skills/task-implement/scripts/codex-effort.py`（其他安装位置用已知 task-implement 路径）。仅采信退出 0 的等级，同轮复用。不符或仍未知立即停报实际值和要求，不做其他查询或派发。
- 自动起步上下文不干净优先全部隔离，否则主会话设计和复审，高风险改独立复审。指定主会话复审而上下文不干净或无法判断时停报，建议新会话。
- `task-handoff` 在 `docs/handoffs/` 起草和修订，用户拍板后定稿。用 `task-implement` 派一个隔离实施员实现和返工。验收前用 `task-review-loop` 只读复审，最多 5 轮。
- 用户确认验收前不勾任务、不提交或推送、不改台账。确认后先按需更新 `HANDOFF_LEDGER.md` 和 `CODEBASE_MAP.md` 再提交。
<!-- fish-996:task-handoff-rules:end -->

### 本项目专属覆盖（供上述 skill 自动继承）

- **任务追踪源**：<!-- 如 `specs/001-xxx/tasks.md` 或 `TODO.md`；无则删除此行 -->
- **项目红线**：
  - <!-- 如：严禁读取 `inputs/` 目录下的任何文件 -->
  - <!-- 如：`artifacts/` 下的历史基线产物只读，审查员严禁运行会写盘的命令 -->
- **验收门禁命令**：
  - 测试：`<!-- 如 pytest / npm test / go test ./... -->`
  - Lint / 类型检查：`<!-- 如 ruff check src tests / npm run lint -->`
  - 只读基线校验（可选）：`<!-- 如 shasum -a 256 -c ... -->`
- **附加产出（可选）**：<!-- 如同步更新 `CHANGELOG.md` / `docs/architecture.md` / 学习笔记 -->
- **项目架构地图（可选）**：<!-- 如 `docs/CODEBASE_MAP.md`；未声明时仅自动探测默认 `docs/CODEBASE_MAP.md` -->
- **上下文台账（可选）**：<!-- 如 `docs/HANDOFF_LEDGER.md`；填 `不启用` 可永久关闭超阈值提示 -->
- **符号大纲命令（可选，零依赖可省略）**：<!-- 如项目自有骨架脚本 / `ctags` 命令；未声明时自动使用内置搜索或 `rg`/`git grep` -->
- **任务模式**：自动选择
- **主会话要求**：High
- **节点模型偏好**：独立设计师和独立审查员默认同系列 High，实施员默认同系列 Medium。可按角色分别指定精确模型和思考等级。
```
