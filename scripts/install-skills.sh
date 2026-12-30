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
  # Native coordination needs no state script. Pin frozen batch-v1 runs before upgrading.
  --target <dst>       Destination preset or directory path (optional when --with-rules is provided)
  --skill <name>       Install only the specified skill (repeatable; default: all)
  --mode symlink|copy  Install via symlink (default, auto-updates on git pull) or copy
  --with-rules <file>  Idempotently append default trigger rules to an AGENTS.md / CLAUDE.md / GEMINI.md file
  --update-rules       In-place update the managed rules block (requires --with-rules; preserves content outside markers)
  --force              Refresh copies or replace symlinks, preserving local additions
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
  # One canonical template for both manual and scripted installations.
  local cr="$1"
  awk -v cr="$cr" '
    /^<!-- fish-996:task-handoff-rules:begin -->/ { copying=1 }
    copying { sub(/\r$/, ""); printf "%s%s\n", $0, cr }
    /^<!-- fish-996:task-handoff-rules:end -->/ { exit }
  ' "$REPO_ROOT/templates/AGENTS-handoff-snippet.md"
}

# Only paths shipped by this skill are candidates for replacement. Back up
# changed files outside the project. Never overwrite through links or remove
# an installation tree, which may also contain user-defined notes and tools.
update_copy() {
  local src="$1" dst="$2" path rel target backup="" stage listing tmp
  listing="$(mktemp "${TMPDIR:-/tmp}/fish996.XXXXXXXX")"
  TMP_FILES+=("$listing")
  find "$src" -mindepth 1 -print0 > "$listing"
  for stage in check install; do
    while IFS= read -r -d '' path; do
      rel="${path#"$src"/}"
      target="$dst/$rel"
      if [ -L "$target" ] || [ -L "$path" ] ||
         { [ ! -f "$path" ] && [ ! -d "$path" ]; } ||
         { [ -e "$target" ] && [ -d "$path" ] && [ ! -d "$target" ]; } ||
         { [ -e "$target" ] && [ -f "$path" ] && [ ! -f "$target" ]; }; then
        echo "Error: incompatible path in copy installation: $rel" >&2
        return 1
      fi
      [ "$stage" = install ] || continue
      if [ -d "$path" ]; then
        mkdir -p "$target"
        continue
      fi
      if [ -f "$target" ]; then
        if cmp -s "$path" "$target"; then continue; fi
        if [ -z "$backup" ]; then
          backup="$(mktemp -d "${TMPDIR:-/tmp}/fish996-backup.XXXXXXXX")"
          echo "Backup: $backup"
        fi
        mkdir -p "$(dirname "$backup/$rel")"
        cp -p "$target" "$backup/$rel"
      fi
      # Atomic replacement also avoids changing any other hard link.
      tmp="$(mktemp "$dst/.fish996.XXXXXXXX")"
      TMP_FILES+=("$tmp")
      cp -p "$path" "$tmp"
      mv -f "$tmp" "$target"
    done < "$listing"
  done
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

if [ -n "$RULES_FILE" ]; then
  MARKER_BEGIN="<!-- fish-996:task-handoff-rules:begin -->"
  MARKER_END="<!-- fish-996:task-handoff-rules:end -->"
  template="$REPO_ROOT/templates/AGENTS-handoff-snippet.md"
  [ -s "$template" ] || { echo "Error: missing rules template" >&2; exit 1; }
  read -r bc ec bl el < <(inspect_markers "$template" "$MARKER_BEGIN" "$MARKER_END")
  if [ "$bc" -ne 1 ] || [ "$ec" -ne 1 ] || [ "$bl" -ge "$el" ]; then
    echo "Error: invalid managed template" >&2
    exit 1
  fi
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

  if ! { [ "$BC" -eq 0 ] && [ "$EC" -eq 0 ]; } &&
     ! { [ "$BC" -eq 1 ] && [ "$EC" -eq 1 ] && [ "$BL" -lt "$EL" ]; }; then
    echo "Error: malformed fish-996 rules markers in $RULES_FILE (begin=$BC at line $BL, end=$EC at line $EL); refusing to modify file." >&2
    exit 1
  fi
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
      if [ -L "$dst" ]; then
        if [ "$DRY_RUN" -eq 0 ]; then unlink "$dst"; fi
      elif [ "$MODE" = copy ] && [ -d "$dst" ] && [ ! "$src" -ef "$dst" ]; then
        if [ "$DRY_RUN" -eq 1 ]; then
          echo "[dry-run] update shipped files in $dst"
        else
          update_copy "$src" "$dst"
          echo "Updated (copy): $skill -> $dst"
        fi
        continue
      else
        echo "Error: refusing to replace a real directory or file: $dst. Move it aside first." >&2
        exit 1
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
  else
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
  fi
fi
