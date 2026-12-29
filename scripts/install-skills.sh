#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
SKILLS_SRC="$REPO_ROOT/skills"

MODE="symlink"
FORCE=0
DRY_RUN=0
UPDATE_RULES=0
TARGET=""
RULES_FILE=""
SELECTED_SKILLS=()
TMP_FILES=()

cleanup() {
  if [ ${#TMP_FILES[@]} -gt 0 ]; then
    rm -f "${TMP_FILES[@]}" 2>/dev/null || true
  fi
}
trap cleanup EXIT

usage() {
  cat <<'EOF'
Usage:
  install-skills.sh --list
  install-skills.sh --target <preset|path> [--skill <name>]... [--mode symlink|copy] [--with-rules <file>] [--update-rules] [--force] [--dry-run]
  install-skills.sh --with-rules <file> [--update-rules] [--dry-run]

Target presets:
  agy-global      ~/.gemini/config/skills
  agy-project     ./.agents/skills
  claude-global   ~/.claude/skills
  claude-project  ./.claude/skills
  codex-global    ~/.codex/skills
  cursor-project  ./.cursor/skills
  <custom path>   Any custom destination directory

Options:
  --list               List all installable skills in this repository
  # Batch v1: co-install task-implement + task-review-loop in one target.
  # Add task-check for manifests or external batches. Check capabilities from the project root.
  --target <dst>       Destination preset or directory path (optional when --with-rules is provided)
  --skill <name>       Install only the specified skill (repeatable; default: all)
  --mode symlink|copy  Install via symlink (default, auto-updates on git pull) or copy
  --with-rules <file>  Idempotently append default trigger rules to an AGENTS.md / CLAUDE.md / GEMINI.md file
  --update-rules       In-place update the managed rules block (requires --with-rules; preserves content outside markers)
  --force              Replace existing skill at destination
  --dry-run            Show planned actions without modifying the filesystem
  -h, --help           Show this help message

Examples:
  ./scripts/install-skills.sh --list
  ./scripts/install-skills.sh --target agy-global
  ./scripts/install-skills.sh --target claude-global --skill task-handoff --skill task-implement --skill task-review-loop
  ./scripts/install-skills.sh --target /path/to/repo/.agents/skills --mode copy --force
  ./scripts/install-skills.sh --target /path/to/repo/.agents/skills --with-rules /path/to/repo/AGENTS.md
  ./scripts/install-skills.sh --with-rules /path/to/repo/AGENTS.md --update-rules
EOF
}

list_available_skills() {
  local d name
  for d in "$SKILLS_SRC"/*/; do
    [ -f "${d}SKILL.md" ] || continue
    name="$(basename "$d")"
    printf '%s\n' "$name"
  done
}

resolve_target() {
  case "$1" in
    agy-global)     printf '%s\n' "$HOME/.gemini/config/skills" ;;
    agy-project)    printf '%s\n' "$PWD/.agents/skills" ;;
    claude-global)  printf '%s\n' "$HOME/.claude/skills" ;;
    claude-project) printf '%s\n' "$PWD/.claude/skills" ;;
    codex-global)   printf '%s\n' "$HOME/.codex/skills" ;;
    cursor-project) printf '%s\n' "$PWD/.cursor/skills" ;;
    *)              printf '%s\n' "$1" ;;
  esac
}

print_managed_rules_block() {
  local cr="$1"
  local line
  while IFS= read -r line; do
    printf '%s%s\n' "$line" "$cr"
  done <<'EOF'
<!-- fish-996:task-handoff-rules:begin -->
## 任务工作流

- 主会话先用已有信息按本次口令、同 Story 已选模式、项目「任务模式」、自动选择的顺序确定分工。受派节点只执行各自协议。
- 除全部隔离或用户明确「本次跳过等级检查」外，主会话实际等级须匹配本次要求、项目「主会话要求」或默认 High。仅 Codex CLI 未提供本轮实际等级时，先运行一次 `python3 -I -B .agents/skills/task-implement/scripts/codex-effort.py`（其他安装位置用已知 task-implement 路径）。仅采信退出 0 的等级，同轮复用。不符或仍未知立即停报实际值和要求，不做其他查询或派发。
- 自动选择默认「主会话实施」。起步上下文不干净选「全部隔离」，高风险或设计后余量不足升为「隔离实施」。指定主会话实施但上下文不通过时停报。
- 仅主会话在本 Story 首次写代码或做实验前确认实施方，可与拍板合问，设计、咨询和只读复审不提前问。尚未确认只问一次「这次由谁实施？可指定主会话、原生独立实施员或客户端与档位，也可说不指定。」未答等待。已指定或明确「不指定」「按原规则」不重问。仅选隔离分工仍需确认。不指定沿用原分工、等级与原生调度，禁止默认外发。单批复用原选择和会话。多批一次确认默认策略和按批覆盖，复测及返工回主责批次原会话，换 Story 重置。用户改选从新指令，分工冲突或需换人先核对。选择不代替开工授权或外发许可。
- 新任务按用户指定、项目「实施粒度」、自动判断选择。旧定稿单无声明即单批，不加步骤。多批仅在同一单写 task-batch v1，开工前按已安装协议核对能力，不可降级。多批自动模式至少升到隔离实施，显式主会话实施冲突先核对。按批新建独立会话，串行写入，核验及到期独立 High 检查点通过后默认继续。用户指定暂停点须停报并等明确继续。
- 多批每个检查点最多 2 轮，最终同版全量后另派全新独立 High 正式复审，最多 5 轮。连续两轮同一阻断未结停报。批次不单独验收、提交或改定稿。
- `task-handoff` 在 `docs/handoffs/` 起草和修订，用户拍板后定稿。获准开工用 `task-implement` 按表实施，验收前用 `task-review-loop` 派独立只读审查员，最多 5 轮。
- 原实施员按验收 ID 自检实际入口、行为反例、同类输入与相邻路径、实跑用例和命令、计数与缺口，自行诊断和复测。主会话核对门禁，裁决后将编号问题原文交原实施员，独立审查员复核红绿证据、回归或异议。
- 明确逻辑缺陷先仅补测试，留未修版本及针对性失败后才改生产。阻断和必须修未结均不通过。仅单批且快照可靠、前证完整、低风险修改封闭时可限定增量复核。
- 用户确认验收前不勾任务、不提交或推送、不改台账。确认后先按需更新 `HANDOFF_LEDGER.md` 和 `CODEBASE_MAP.md` 再提交。

| 任务模式 | 设计 | 实施与返工 | 只读复审 |
|---|---|---|---|
| 主会话实施 | 主会话 | 主会话 | 独立 |
| 隔离实施 | 主会话 | 隔离 | 独立 |
| 全部隔离 | 隔离 | 隔离 | 独立 |
<!-- fish-996:task-handoff-rules:end -->
EOF
}

detect_file_crlf() {
  local file="$1"
  local cr
  cr="$(printf '\r')"
  awk -v cr="$cr" '
    {
      n = length($0)
      if (n > 0 && substr($0, n, 1) == cr) { found = 1; exit }
    }
    END { exit (found ? 0 : 1) }
  ' "$file"
}

inspect_markers() {
  local file="$1"
  local begin_marker="$2"
  local end_marker="$3"
  local cr
  cr="$(printf '\r')"
  awk -v bm="$begin_marker" -v em="$end_marker" -v cr="$cr" '
    BEGIN { bc = 0; ec = 0; bl = 0; el = 0 }
    {
      line = $0
      n = length(line)
      if (n > 0 && substr(line, n, 1) == cr) {
        line = substr(line, 1, n - 1)
      }
      sub(/[ \t]+$/, "", line)
      if (line == bm) { bc++; if (bl == 0) bl = NR }
      if (line == em) { ec++; if (el == 0) el = NR }
    }
    END { printf "%d %d %d %d\n", bc, ec, bl, el }
  ' "$file"
}

while [ $# -gt 0 ]; do
  case "$1" in
    --list)
      list_available_skills
      exit 0
      ;;
    --target)
      [ $# -ge 2 ] || { echo "Error: --target requires a value" >&2; exit 1; }
      TARGET="$2"
      shift 2
      ;;
    --skill)
      [ $# -ge 2 ] || { echo "Error: --skill requires a value" >&2; exit 1; }
      SELECTED_SKILLS+=("$2")
      shift 2
      ;;
    --mode)
      [ $# -ge 2 ] || { echo "Error: --mode requires symlink or copy" >&2; exit 1; }
      MODE="$2"
      shift 2
      ;;
    --with-rules)
      [ $# -ge 2 ] || { echo "Error: --with-rules requires a value" >&2; exit 1; }
      RULES_FILE="$2"
      shift 2
      ;;
    --update-rules)
      UPDATE_RULES=1
      shift
      ;;
    --force)
      FORCE=1
      shift
      ;;
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Error: unknown argument '$1'" >&2
      usage >&2
      exit 1
      ;;
  esac
done

if [ "$UPDATE_RULES" -eq 1 ] && [ -z "$RULES_FILE" ]; then
  echo "Error: --update-rules requires --with-rules <file>." >&2
  usage >&2
  exit 1
fi

if [ -z "$TARGET" ] && [ -z "$RULES_FILE" ]; then
  echo "Error: --target or --with-rules is required (or use --list)." >&2
  usage >&2
  exit 1
fi

if [ "$MODE" != "symlink" ] && [ "$MODE" != "copy" ]; then
  echo "Error: --mode must be 'symlink' or 'copy' (got '$MODE')." >&2
  exit 1
fi

if [ -n "$TARGET" ]; then
  if [ ${#SELECTED_SKILLS[@]} -eq 0 ]; then
    while IFS= read -r s; do
      [ -n "$s" ] && SELECTED_SKILLS+=("$s")
    done < <(list_available_skills)
  fi

  if [ ${#SELECTED_SKILLS[@]} -eq 0 ]; then
    echo "Error: no skills found under $SKILLS_SRC" >&2
    exit 1
  fi

  DEST_DIR="$(resolve_target "$TARGET")"

  if [ "$DRY_RUN" -eq 0 ]; then
    mkdir -p "$DEST_DIR"
  else
    echo "[dry-run] mkdir -p $DEST_DIR"
  fi

  for skill in "${SELECTED_SKILLS[@]}"; do
    if [[ "$skill" == *"/"* || "$skill" == ".." || "$skill" == "." ]]; then
      echo "Error: invalid skill name '$skill'" >&2
      exit 1
    fi

    src="$SKILLS_SRC/$skill"
    if [ ! -f "$src/SKILL.md" ]; then
      echo "Error: skill '$skill' not found at $src/SKILL.md" >&2
      exit 1
    fi

    dst="$DEST_DIR/$skill"
    if [ -e "$dst" ] || [ -L "$dst" ]; then
      if [ "$FORCE" -ne 1 ]; then
        echo "Error: destination already exists: $dst (re-run with --force to replace)" >&2
        exit 1
      fi
      if [ "$DRY_RUN" -eq 1 ]; then
        echo "[dry-run] rm -rf $dst"
      else
        rm -rf "$dst"
      fi
    fi

    if [ "$MODE" = "symlink" ]; then
      if [ "$DRY_RUN" -eq 1 ]; then
        echo "[dry-run] ln -s $src $dst"
      else
        ln -s "$src" "$dst"
        echo "Installed (symlink): $skill -> $dst"
      fi
    else
      if [ "$DRY_RUN" -eq 1 ]; then
        echo "[dry-run] cp -R $src $dst"
      else
        cp -R "$src" "$dst"
        echo "Installed (copy): $skill -> $dst"
      fi
    fi
  done
fi

if [ -n "$RULES_FILE" ]; then
  MARKER_BEGIN="<!-- fish-996:task-handoff-rules:begin -->"
  MARKER_END="<!-- fish-996:task-handoff-rules:end -->"
  BC=0
  EC=0
  BL=0
  EL=0
  EOL_CR=""

  if [ -f "$RULES_FILE" ]; then
    read -r BC EC BL EL < <(inspect_markers "$RULES_FILE" "$MARKER_BEGIN" "$MARKER_END")
    if detect_file_crlf "$RULES_FILE"; then
      EOL_CR="$(printf '\r')"
    fi
  fi

  if [ "$BC" -eq 0 ] && [ "$EC" -eq 0 ]; then
    if [ "$DRY_RUN" -eq 1 ]; then
      echo "[dry-run] append default trigger rules to $RULES_FILE"
    else
      mkdir -p "$(dirname "$RULES_FILE")"
      if [ -s "$RULES_FILE" ]; then
        if [ -n "$(tail -c 1 "$RULES_FILE" | tr -d '\n\r')" ]; then
          printf '%s\n' "$EOL_CR" >> "$RULES_FILE"
        fi
        printf '%s\n' "$EOL_CR" >> "$RULES_FILE"
      fi
      print_managed_rules_block "$EOL_CR" >> "$RULES_FILE"
      echo "Appended default trigger rules to: $RULES_FILE"
    fi
  elif [ "$BC" -eq 1 ] && [ "$EC" -eq 1 ] && [ "$BL" -lt "$EL" ]; then
    if [ "$UPDATE_RULES" -eq 0 ]; then
      echo "Rules already present in $RULES_FILE (skipped)."
    elif [ "$DRY_RUN" -eq 1 ]; then
      echo "[dry-run] update managed rules block in $RULES_FILE"
    else
      BLOCK_TMP="$(mktemp "${TMPDIR:-/tmp}/fish996.XXXXXX")"
      TMP_FILES+=("$BLOCK_TMP")
      OUT_TMP="$(mktemp "${TMPDIR:-/tmp}/fish996.XXXXXX")"
      TMP_FILES+=("$OUT_TMP")
      print_managed_rules_block "$EOL_CR" > "$BLOCK_TMP"
      # Stream the untouched bytes verbatim, including an unterminated suffix.
      {
        if [ "$BL" -gt 1 ]; then head -n "$((BL-1))" "$RULES_FILE"; fi
        cat "$BLOCK_TMP"
        tail -n "+$((EL+1))" "$RULES_FILE"
      } > "$OUT_TMP"
      cat "$OUT_TMP" > "$RULES_FILE"
      echo "Updated managed rules block in: $RULES_FILE"
    fi
  else
    echo "Error: malformed fish-996 rules markers in $RULES_FILE (begin=$BC at line $BL, end=$EC at line $EL); refusing to modify file." >&2
    exit 1
  fi
fi
