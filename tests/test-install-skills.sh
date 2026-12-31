#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
INSTALL_SH="$REPO_ROOT/scripts/install-skills.sh"
SNIPPET_MD="$REPO_ROOT/templates/AGENTS-handoff-snippet.md"

TMP_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/fish996-test.XXXXXX")"
trap 'rm -rf "$TMP_ROOT"' EXIT

PASS_COUNT=0

fail() {
  echo "FAIL: $*" >&2
  exit 1
}

pass() {
  PASS_COUNT=$((PASS_COUNT + 1))
  echo "PASS [$PASS_COUNT]: $1"
}

file_hash() {
  git hash-object -- "$1"
}

file_perm_str() {
  # Cross-platform POSIX permission string (e.g., -rw-------) via ls -l on resolved target
  ls -l "$1" | awk '{print $1}' | cut -c 1-10
}

# Copy upgrades must never discard local additions or follow a redirected subdirectory.
upgrade="$TMP_ROOT/upgrade"
copy=(bash "$INSTALL_SH" --target "$upgrade" --mode copy --skill task-implement)
"${copy[@]}" >/dev/null
printf 'local note\n' > "$upgrade/task-implement/local.md"
printf 'local override\n' > "$upgrade/task-implement/references/note.txt"
printf 'changed\n' > "$upgrade/task-implement/SKILL.md"
TMPDIR="$TMP_ROOT" "${copy[@]}" --force >"$TMP_ROOT/update.txt"
test -s "$upgrade/task-implement/local.md" || fail 'copy upgrade discarded local addition'
test -s "$upgrade/task-implement/references/note.txt" || fail 'copy upgrade discarded nested addition'
cmp "$upgrade/task-implement/SKILL.md" "$REPO_ROOT/skills/task-implement/SKILL.md"
backup=$(sed -n 's/^Backup: //p' "$TMP_ROOT/update.txt")
grep -qx changed "$backup/SKILL.md" || fail 'lost customized version of a managed file'
if bash "$INSTALL_SH" --target "$upgrade" --skill task-implement --mode symlink --force > /dev/null 2>&1; then
  fail 'symlink install removed an existing real directory'
fi
test -s "$upgrade/task-implement/local.md" || fail 'lost local file on refused mode switch'
# A bad rule block or a failed file listing must abort before touching installed content.
printf 'keep me\n' > "$upgrade/task-implement/SKILL.md"
printf '<!-- fish-996:task-handoff-rules:begin -->\n' > "$TMP_ROOT/malformed"
if TMPDIR="$TMP_ROOT" "${copy[@]}" --force --with-rules "$TMP_ROOT/malformed" --update-rules >/dev/null 2>&1; then
  fail 'invalid rules accepted'
fi
grep -qx 'keep me' "$upgrade/task-implement/SKILL.md" || fail 'invalid rules caused partial upgrade'
mkdir "$TMP_ROOT/fixture-bin"
printf '#!/bin/sh\nprintf "%%s\\0" "$1/SKILL.md"\nexit 1\n' > "$TMP_ROOT/fixture-bin/find"
chmod +x "$TMP_ROOT/fixture-bin/find"
if PATH="$TMP_ROOT/fixture-bin:$PATH" "${copy[@]}" --force >/dev/null 2>&1; then
  fail 'reported an upgrade after failed source listing'
fi
grep -qx 'keep me' "$upgrade/task-implement/SKILL.md" || fail 'modified copy after failed source listing'
mv "$upgrade/task-implement/references" "$TMP_ROOT/elsewhere"
ln -s "$TMP_ROOT/elsewhere" "$upgrade/task-implement/references"
printf 'outside\n' > "$TMP_ROOT/elsewhere/isolation.md"
if "${copy[@]}" --force > /dev/null 2>&1; then fail 'followed an unexpected destination symlink'; fi
grep -qx outside "$TMP_ROOT/elsewhere/isolation.md" || fail 'modified a file outside the skill'
pass "Copy updates preserve custom files, back up changed managed files and refuse symlink pivots"

# 1. Contract parity: install-skills.sh managed block == templates/AGENTS-handoff-snippet.md managed block
t1_dir="$TMP_ROOT/t1"
mkdir -p "$t1_dir"
bash "$INSTALL_SH" --with-rules "$t1_dir/generated.md" >/dev/null
awk '
  /^<!-- fish-996:task-handoff-rules:begin -->$/ { in_block=1 }
  in_block { print }
  /^<!-- fish-996:task-handoff-rules:end -->$/ { in_block=0 }
' "$SNIPPET_MD" > "$t1_dir/snippet_block.md"
[ -s "$t1_dir/snippet_block.md" ] || fail "T1: failed to extract managed block from snippet"
cmp -s "$t1_dir/generated.md" "$t1_dir/snippet_block.md" || {
  diff -u "$t1_dir/snippet_block.md" "$t1_dir/generated.md" >&2 || true
  fail "T1: install-skills.sh managed block diverges from AGENTS-handoff-snippet.md"
}
pass "Managed rules block matches AGENTS-handoff-snippet.md byte-for-byte"

# 2. Legacy regression: --target + --with-rules first run & idempotent second run
t2_dir="$TMP_ROOT/t2"
mkdir -p "$t2_dir"
bash "$INSTALL_SH" --target "$t2_dir/skills" --with-rules "$t2_dir/AGENTS.md" >/dev/null
[ -L "$t2_dir/skills/task-handoff" ] || fail "T2: task-handoff symlink missing"
[ -L "$t2_dir/skills/task-implement" ] || fail "T2: task-implement symlink missing"
[ -L "$t2_dir/skills/task-review-loop" ] || fail "T2: task-review-loop symlink missing"
h_before="$(file_hash "$t2_dir/AGENTS.md")"
out2="$(bash "$INSTALL_SH" --target "$t2_dir/skills" --force --with-rules "$t2_dir/AGENTS.md")"
case "$out2" in
  *"skipped"*) ;;
  *) fail "T2: expected 'skipped' on second --with-rules run, got: $out2" ;;
esac
h_after="$(file_hash "$t2_dir/AGENTS.md")"
[ "$h_before" = "$h_after" ] || fail "T2: AGENTS.md changed on idempotent skip"
pass "Legacy --target + --with-rules first run and idempotent skip"

# 3. Positive: standalone --with-rules --update-rules (without --target) preserves surrounding content byte-for-byte
t3_dir="$TMP_ROOT/t3"
mkdir -p "$t3_dir"
cat <<'EOF' > "$t3_dir/prefix.md"
# Project Rules

Custom intro line.

EOF
cat <<'EOF' > "$t3_dir/suffix.md"

### 本项目专属覆盖
- 自定义红线：严禁触碰 legacy/
EOF
{
  cat "$t3_dir/prefix.md"
  printf '<!-- fish-996:task-handoff-rules:begin -->\nOLD MANAGED CONTENT\n<!-- fish-996:task-handoff-rules:end -->\n'
  cat "$t3_dir/suffix.md"
} > "$t3_dir/AGENTS.md"
{
  cat "$t3_dir/prefix.md"
  cat "$t1_dir/snippet_block.md"
  cat "$t3_dir/suffix.md"
} > "$t3_dir/expected.md"
bash "$INSTALL_SH" --with-rules "$t3_dir/AGENTS.md" --update-rules >/dev/null
cmp -s "$t3_dir/AGENTS.md" "$t3_dir/expected.md" || {
  diff -u "$t3_dir/expected.md" "$t3_dir/AGENTS.md" >&2 || true
  fail "T3: updated AGENTS.md does not match exact byte-for-byte expectation"
}
pass "Standalone --with-rules --update-rules replaces block and preserves custom content byte-for-byte"

# 4. Positive: combined --target --force --with-rules --update-rules
t4_dir="$TMP_ROOT/t4"
mkdir -p "$t4_dir"
cp "$t3_dir/AGENTS.md" "$t4_dir/AGENTS.md"
awk '{ gsub(/task-review-loop/, "STALE_REVIEWER"); print }' "$t4_dir/AGENTS.md" > "$t4_dir/AGENTS.tmp"
mv "$t4_dir/AGENTS.tmp" "$t4_dir/AGENTS.md"
bash "$INSTALL_SH" --target "$t4_dir/skills" --force --with-rules "$t4_dir/AGENTS.md" --update-rules >/dev/null
[ -L "$t4_dir/skills/task-handoff" ] || fail "T4: task-handoff symlink missing"
[ -L "$t4_dir/skills/task-implement" ] || fail "T4: task-implement symlink missing"
[ -L "$t4_dir/skills/task-review-loop" ] || fail "T4: task-review-loop symlink missing"
grep -Fq "task-implement" "$t4_dir/AGENTS.md" || fail "T4: rules block missing task-implement"
grep -Fq "task-review-loop" "$t4_dir/AGENTS.md" || fail "T4: rules block not refreshed"
! grep -Fq "STALE_REVIEWER" "$t4_dir/AGENTS.md" || fail "T4: stale text remained"
cmp -s "$t3_dir/AGENTS.md" "$t4_dir/AGENTS.md" || fail "T4: refreshed file differs"
pass "Combined --target --force --with-rules --update-rules"

# 5. Boundary: CRLF file --update-rules and no-marker append preserve CRLF with zero mixing
t5_dir="$TMP_ROOT/t5"
mkdir -p "$t5_dir"
CR="$(printf '\r')"
awk -v cr="$CR" '{ printf "%s%s\n", $0, cr }' <<'EOF' > "$t5_dir/crlf_update.md"
# Win Header
<!-- fish-996:task-handoff-rules:begin -->
OLD WIN BLOCK
<!-- fish-996:task-handoff-rules:end -->
# Win Footer
EOF
bash "$INSTALL_SH" --with-rules "$t5_dir/crlf_update.md" --update-rules >/dev/null
grep -Fq "task-review-loop" "$t5_dir/crlf_update.md" || fail "T5a: CRLF update missing new block"
grep -Fq "# Win Header" "$t5_dir/crlf_update.md" || fail "T5a: CRLF header lost"
grep -Fq "# Win Footer" "$t5_dir/crlf_update.md" || fail "T5a: CRLF footer lost"
# Assert EVERY line ends with CR (zero LF-only lines)
awk -v cr="$CR" '
  {
    n = length($0)
    if (n == 0 || substr($0, n, 1) != cr) { bad = NR; exit 1 }
  }
' "$t5_dir/crlf_update.md" || fail "T5a: mixed CRLF/LF detected after --update-rules"

awk -v cr="$CR" '{ printf "%s%s\n", $0, cr }' <<'EOF' > "$t5_dir/crlf_append.md"
# Win Fresh
EOF
{
  printf '# Win Fresh%s\n%s\n' "$CR" "$CR"
  awk -v cr="$CR" '{ printf "%s%s\n", $0, cr }' "$t1_dir/snippet_block.md"
} > "$t5_dir/crlf_append_expected.md"
bash "$INSTALL_SH" --with-rules "$t5_dir/crlf_append.md" >/dev/null
cmp -s "$t5_dir/crlf_append.md" "$t5_dir/crlf_append_expected.md" || {
  diff -u "$t5_dir/crlf_append_expected.md" "$t5_dir/crlf_append.md" >&2 || true
  fail "T5b: CRLF append output does not match byte-for-byte expected CRLF content"
}
pass "CRLF files preserve CRLF line endings with zero CRLF/LF mixing"

# 6. Boundary: inline code and 4-space indented code block marker examples are NOT misidentified
t6_dir="$TMP_ROOT/t6"
mkdir -p "$t6_dir"
cat <<'EOF' > "$t6_dir/body.md"
# Docs Mentioning Markers

Inline reference: `<!-- fish-996:task-handoff-rules:begin -->` and `<!-- fish-996:task-handoff-rules:end -->`.

Indented example block:

    <!-- fish-996:task-handoff-rules:begin -->
    Example indented content
    <!-- fish-996:task-handoff-rules:end -->
EOF
cp "$t6_dir/body.md" "$t6_dir/AGENTS.md"
{
  cat "$t6_dir/body.md"
  printf '\n'
  cat "$t1_dir/snippet_block.md"
} > "$t6_dir/expected.md"
bash "$INSTALL_SH" --with-rules "$t6_dir/AGENTS.md" >/dev/null
cmp -s "$t6_dir/AGENTS.md" "$t6_dir/expected.md" || {
  diff -u "$t6_dir/expected.md" "$t6_dir/AGENTS.md" >&2 || true
  fail "T6a: --with-rules output mismatch when inline/indented marker examples exist"
}
# Mutate ONLY the real top-level managed block to stale text, then verify --update-rules refreshes ONLY the top-level block
{
  cat "$t6_dir/body.md"
  printf '\n<!-- fish-996:task-handoff-rules:begin -->\nSTALE TOP LEVEL\n<!-- fish-996:task-handoff-rules:end -->\n'
} > "$t6_dir/AGENTS.md"
bash "$INSTALL_SH" --with-rules "$t6_dir/AGENTS.md" --update-rules >/dev/null
cmp -s "$t6_dir/AGENTS.md" "$t6_dir/expected.md" || {
  diff -u "$t6_dir/expected.md" "$t6_dir/AGENTS.md" >&2 || true
  fail "T6b: --update-rules did not refresh top-level block cleanly or altered inline/indented examples"
}
pass "Inline code and indented code block marker examples are not misidentified"

# 7. Boundary: no marker + missing trailing newline appends cleanly without gluing
t7_dir="$TMP_ROOT/t7"
mkdir -p "$t7_dir"
printf '# No Trailing Newline' > "$t7_dir/AGENTS.md"
bash "$INSTALL_SH" --with-rules "$t7_dir/AGENTS.md" --update-rules >/dev/null
first_line="$(head -n 1 "$t7_dir/AGENTS.md")"
second_line="$(sed -n '2p' "$t7_dir/AGENTS.md")"
third_line="$(sed -n '3p' "$t7_dir/AGENTS.md")"
[ "$first_line" = "# No Trailing Newline" ] || fail "T7: line 1 glued: $first_line"
[ -z "$second_line" ] || fail "T7: expected blank separator on line 2, got: $second_line"
[ "$third_line" = "<!-- fish-996:task-handoff-rules:begin -->" ] || fail "T7: marker missing on line 3: $third_line"
pass "No-marker file without trailing newline appends cleanly without gluing"

# 8. Boundary: symlink target + 0600 permissions preserved on --update-rules (verified against stale block)
t8_dir="$TMP_ROOT/t8"
mkdir -p "$t8_dir"
{
  cat "$t3_dir/prefix.md"
  printf '<!-- fish-996:task-handoff-rules:begin -->\nOLD_SYMLINK_BLOCK\n<!-- fish-996:task-handoff-rules:end -->\n'
  cat "$t3_dir/suffix.md"
} > "$t8_dir/real_agents.md"
chmod 0600 "$t8_dir/real_agents.md"
ln -s "$t8_dir/real_agents.md" "$t8_dir/link_agents.md"
perm_before="$(file_perm_str "$t8_dir/real_agents.md")"
[ "$perm_before" = "-rw-------" ] || fail "T8: setup perm mismatch: $perm_before"
bash "$INSTALL_SH" --with-rules "$t8_dir/link_agents.md" --update-rules >/dev/null
[ -L "$t8_dir/link_agents.md" ] || fail "T8: symlink was replaced by regular file"
perm_after="$(file_perm_str "$t8_dir/real_agents.md")"
[ "$perm_after" = "$perm_before" ] || fail "T8: permissions changed from $perm_before to $perm_after"
! grep -Fq "OLD_SYMLINK_BLOCK" "$t8_dir/real_agents.md" || fail "T8: stale block still present after symlink update"
cmp -s "$t8_dir/real_agents.md" "$t3_dir/expected.md" || {
  diff -u "$t3_dir/expected.md" "$t8_dir/real_agents.md" >&2 || true
  fail "T8: underlying symlink target did not match expected updated content"
}
pass "Symlink and 0600 permissions preserved on --update-rules with verified content update"

# 9. Boundary: --dry-run does not modify disk
t9_dir="$TMP_ROOT/t9"
mkdir -p "$t9_dir"
cat <<'EOF' > "$t9_dir/AGENTS.md"
<!-- fish-996:task-handoff-rules:begin -->
OLD
<!-- fish-996:task-handoff-rules:end -->
EOF
h9_before="$(file_hash "$t9_dir/AGENTS.md")"
out9="$(bash "$INSTALL_SH" --with-rules "$t9_dir/AGENTS.md" --update-rules --dry-run)"
case "$out9" in
  *"[dry-run]"*) ;;
  *) fail "T9: expected [dry-run] output, got: $out9" ;;
esac
h9_after="$(file_hash "$t9_dir/AGENTS.md")"
[ "$h9_before" = "$h9_after" ] || fail "T9: --dry-run modified file on disk"
pass "--dry-run leaves disk untouched"

# 10. Negative: invalid CLI argument combinations (strict non-zero exit code + stderr assertions)
t10_dir="$TMP_ROOT/t10"
mkdir -p "$t10_dir"
if bash "$INSTALL_SH" --update-rules >/dev/null 2>"$t10_dir/err10a.log"; then
  fail "T10a: --update-rules without --with-rules unexpectedly succeeded (exit 0)"
fi
grep -Fq "requires --with-rules" "$t10_dir/err10a.log" || fail "T10a: unexpected stderr: $(cat "$t10_dir/err10a.log")"

if bash "$INSTALL_SH" >/dev/null 2>"$t10_dir/err10b.log"; then
  fail "T10b: invoking with neither --target nor --with-rules unexpectedly succeeded (exit 0)"
fi
grep -Fq -- "--target or --with-rules is required" "$t10_dir/err10b.log" || fail "T10b: unexpected stderr: $(cat "$t10_dir/err10b.log")"
pass "Invalid CLI argument combinations fail with non-zero exit and clear stderr"

# 11. Negative: malformed markers Fail-Closed on BOTH --update-rules and default --with-rules
t11_dir="$TMP_ROOT/t11"
mkdir -p "$t11_dir"

cat <<'EOF' > "$t11_dir/missing_end.md"
<!-- fish-996:task-handoff-rules:begin -->
ORPHAN
EOF

cat <<'EOF' > "$t11_dir/missing_begin.md"
ORPHAN
<!-- fish-996:task-handoff-rules:end -->
EOF

cat <<'EOF' > "$t11_dir/reversed.md"
<!-- fish-996:task-handoff-rules:end -->
<!-- fish-996:task-handoff-rules:begin -->
EOF

cat <<'EOF' > "$t11_dir/dup_begin.md"
<!-- fish-996:task-handoff-rules:begin -->
<!-- fish-996:task-handoff-rules:begin -->
<!-- fish-996:task-handoff-rules:end -->
EOF

for bad_file in "$t11_dir/missing_end.md" "$t11_dir/missing_begin.md" "$t11_dir/reversed.md" "$t11_dir/dup_begin.md"; do
  hb="$(file_hash "$bad_file")"
  if bash "$INSTALL_SH" --with-rules "$bad_file" --update-rules >/dev/null 2>"$t11_dir/err.log"; then
    fail "T11: --update-rules should have failed on $bad_file"
  fi
  grep -Fq "malformed fish-996 rules markers" "$t11_dir/err.log" || fail "T11: missing marker error message for $bad_file"
  [ "$(file_hash "$bad_file")" = "$hb" ] || fail "T11: $bad_file modified on --update-rules failure"

  if bash "$INSTALL_SH" --with-rules "$bad_file" >/dev/null 2>"$t11_dir/err.log"; then
    fail "T11: default --with-rules should have failed closed on $bad_file"
  fi
  grep -Fq "malformed fish-996 rules markers" "$t11_dir/err.log" || fail "T11: missing marker error message on default --with-rules for $bad_file"
  [ "$(file_hash "$bad_file")" = "$hb" ] || fail "T11: $bad_file modified on default --with-rules failure"
done
pass "Malformed markers fail closed with zero disk modification on both --with-rules and --update-rules"

# 12. Positive: --list outputs all 5 skills and --skill task-implement installs standalone in symlink & copy modes
t12_dir="$TMP_ROOT/t12"
mkdir -p "$t12_dir"
list_out="$(bash "$INSTALL_SH" --list | LC_ALL=C sort)"
expected_list="$(printf 'brainstorm\ntask-check\ntask-handoff\ntask-implement\ntask-review-loop')"
task_skills="$(printf 'task-handoff\ntask-implement\ntask-review-loop')"
[ "$list_out" = "$expected_list" ] || fail "T12: --list mismatch; got: $list_out"

bash "$INSTALL_SH" --target "$t12_dir/sym" --skill task-implement --mode symlink >/dev/null
[ -L "$t12_dir/sym/task-implement" ] || fail "T12a: task-implement symlink missing"
[ -s "$t12_dir/sym/task-implement/SKILL.md" ] || fail "T12a: SKILL.md missing or empty"
[ -s "$t12_dir/sym/task-implement/references/implementer-protocol.md" ] || fail "T12a: implementer-protocol.md missing or empty"
[ ! -e "$t12_dir/sym/task-handoff" ] && [ ! -L "$t12_dir/sym/task-handoff" ] || fail "T12a: unexpected task-handoff installed"
[ ! -e "$t12_dir/sym/task-review-loop" ] && [ ! -L "$t12_dir/sym/task-review-loop" ] || fail "T12a: unexpected task-review-loop installed"

bash "$INSTALL_SH" --target "$t12_dir/cpy" --skill task-implement --mode copy >/dev/null
[ -d "$t12_dir/cpy/task-implement" ] && [ ! -L "$t12_dir/cpy/task-implement" ] || fail "T12b: task-implement copied dir missing"
[ -s "$t12_dir/cpy/task-implement/SKILL.md" ] || fail "T12b: copied SKILL.md missing or empty"
[ -s "$t12_dir/cpy/task-implement/references/implementer-protocol.md" ] || fail "T12b: copied implementer-protocol.md missing or empty"
[ ! -e "$t12_dir/cpy/task-handoff" ] && [ ! -L "$t12_dir/cpy/task-handoff" ] || fail "T12b: unexpected task-handoff copied"
[ ! -e "$t12_dir/cpy/task-review-loop" ] && [ ! -L "$t12_dir/cpy/task-review-loop" ] || fail "T12b: unexpected task-review-loop copied"
pass "--list returns all 5 skills and standalone --skill task-implement works in symlink and copy modes"

# 13. Lazy references must resolve even when only one skill is copied.
for skill in $expected_list; do
  target="$TMP_ROOT/t13/$skill"
  bash "$INSTALL_SH" --target "$target" --skill "$skill" --mode copy >/dev/null
  for doc in "$target/$skill/SKILL.md" "$target/$skill"/references/*.md; do
    [ -s "$doc" ] || fail "T13: missing document $doc"
    while IFS= read -r link; do
      [ -s "$(dirname "$doc")/$link" ] || fail "T13: broken link $link in $doc"
    done < <(grep -Eo '\]\(\./[^)]*\.md\)' "$doc" | cut -c 3- | sed 's/)$//')
  done
done
pass "Local Markdown links resolve in standalone skill copies"

# Role-specific instructions must travel with each independent copy.
for pair in task-handoff/handoff-template task-implement/implementer-protocol task-review-loop/reviewer-protocol; do
  skill=${pair%/*}
  protocol="$TMP_ROOT/t13/$skill/$skill/references/${pair#*/}.md"
  for term in 行为反例 相邻路径; do
    grep -Fq "$term" "$protocol" || fail "T13: missing $term in $pair"
  done
done
grep -Fq '必须修' "$SNIPPET_MD" || fail "T13: incomplete review rule"
designer="$TMP_ROOT/t13/task-handoff/task-handoff/references/handoff-template.md"
external="$TMP_ROOT/t13/task-implement/task-implement/references/legacy-external.md"
for term in '约束与授权范围' '未结编号与原文位置' '增量计数' 'designer'; do
  grep -Fq "$term" "$designer" || fail "T13: missing designer handoff $term"
done
for term in '行为反例' '同类输入' '相邻路径'; do
  grep '"coverage":' "$external" | grep -Fq "$term" || fail "T13: missing coverage $term"
done
grep '"red":' "$external" | grep -Fq '未修版本' || fail "T13: missing red baseline"
pass "Standalone protocols carry the acceptance matrix and managed review rule"

# 14. The first section must be available locally before any reference lookup.
for skill in $task_skills; do
  awk '/^## / { section++ } section == 1' \
    "$TMP_ROOT/t13/$skill/$skill/SKILL.md" > "$TMP_ROOT/$skill.preflight"
  [ -s "$TMP_ROOT/$skill.preflight" ] || fail "T14: missing preflight in $skill"
  cmp -s "$TMP_ROOT/task-handoff.preflight" "$TMP_ROOT/$skill.preflight" ||
    fail "T14: inconsistent standalone workflow preflight in $skill"
done
pass "Standalone entrypoints share the same first-stage routing and effort checks"

# Check distribution of the stop branches before the longer procedures.
missing=0
for term in '到此结束，不查等级、不问实施方、不派发、不写单、不独审' 'AGENTS.md/CLAUDE.md/GEMINI.md' 'python3 -I -B .agents/skills/task-implement/scripts/codex-effort.py' '禁止轻量绕过'; do
  grep -Fq "$term" "$TMP_ROOT/task-handoff.preflight" || { echo "T14: missing $term" >&2; missing=1; }
done
short="$TMP_ROOT/t13/task-handoff/task-handoff/SKILL.md"
for term in '短单到此结束' '跨端' '用户拍板' '开工授权' '真实入口' '验收'; do
  sed '/^## 完整单/,$d' "$short" | grep -Fq "$term" || { echo "T14: short path missing $term" >&2; missing=1; }
done
[ "$missing" = 0 ] || fail "T14: standalone routes incomplete"

# Compare the actual installed text, including standalone links. These are
# distribution and wording checks, not a model-behavior evaluation.
sed '1d; /^- task-handoff /,$d' "$t1_dir/generated.md" > "$TMP_ROOT/canonical"
for skill in $task_skills; do
  cmp -s "$TMP_ROOT/canonical" "$TMP_ROOT/$skill.preflight" ||
    fail "T14: $skill standalone routing differs from managed rules"
  bash "$INSTALL_SH" --target "$TMP_ROOT/t14/$skill" --skill "$skill" --mode symlink >/dev/null
  linked="$TMP_ROOT/t14/$skill/$skill"
  [ -L "$linked" ] && cmp -s "$linked/SKILL.md" "$TMP_ROOT/t13/$skill/$skill/SKILL.md" ||
    fail "T14: $skill standalone link unreadable or differs from copy"
done
pass "Managed text matches each standalone copy and linked entrypoint"

for term in '只读调研' '正式设计' '文案错字' '默认至少 High' '不可比'; do
  grep -Fq "$term" "$TMP_ROOT/canonical" || fail "T14: missing routing guidance $term"
done
for term in '固定 High 不接受 xhigh' '至少 High 接受 xhigh'; do
  grep -Fq "$term" "$SNIPPET_MD" || fail "T14: missing effort example $term"
done
grep -Fq 'Codex High < xhigh' "$TMP_ROOT/canonical" || fail "T14: missing installed Codex effort order"
for entry in "$t1_dir/generated.md" "$short" "$TMP_ROOT/t13/task-implement/task-implement/SKILL.md"; do
  for term in '已指定' '未答等待' '仅选隔离'; do
    grep -Fq "$term" "$entry" || fail "T14: missing implementation selection rule $term"
  done
done
review="$TMP_ROOT/t13/task-review-loop/task-review-loop"
for term in '正式首审整单同版全量实跑' 'review ID RUN' '影子对照' '独审复核全部验收覆盖' '从未参与该 Story' '六类实证' '建议不阻断' '直接整体续审' '可还原快照' '全部未结项'; do
  grep -Fq "$term" "$review/SKILL.md" || fail "T14: missing review guidance $term"
done
for term in '查完其余' 'review ID RUN' '同根因家族' '建议不阻断'; do
  grep -Fq "$term" "$review/references/reviewer-protocol.md" || fail "T14: missing reviewer guidance $term"
done
pass "Installed routing examples and review safeguards are present"

# 15. Project-specific role and effort settings survive managed-rule refreshes.
t15_dir="$TMP_ROOT/t15"
mkdir -p "$t15_dir"
cat > "$t15_dir/custom" <<'EOF'
- 任务模式：隔离实施
- 主会话要求：XHigh
- 节点模型偏好：实施员 Medium，独立审查员 High
EOF
cat > "$t15_dir/AGENTS.md" <<'EOF'
<!-- fish-996:task-handoff-rules:begin -->
旧的项目规则
<!-- fish-996:task-handoff-rules:end -->
EOF
cat "$t15_dir/custom" >> "$t15_dir/AGENTS.md"
cat "$t1_dir/generated.md" "$t15_dir/custom" > "$t15_dir/expected"
for run in 1 2; do
  bash "$INSTALL_SH" --with-rules "$t15_dir/AGENTS.md" --update-rules >/dev/null
  cmp -s "$t15_dir/expected" "$t15_dir/AGENTS.md" ||
    fail "T15: user workflow settings altered on update $run"
done
pass "Repeated rule refreshes preserve project mode and effort overrides"

# 16. Check the actual role assignments in the installed rules and standalone skills.
LC_ALL=C sort > "$TMP_ROOT/roles.expected" <<'EOF'
默认 隔离实施
主会话实施 主会话 主会话 独立
隔离实施 主会话 隔离 独立
全部隔离 隔离 隔离 独立
EOF
for rules in "$t1_dir/generated.md" "$TMP_ROOT"/*.preflight; do
  for marker in task-case ready proof; do
    grep -Fq "$marker" "$rules" || fail "missing frozen single-task guard $marker in $rules"
  done
  awk -F'[|]' '
    /默认「/ { sub(/^.*默认「/, ""); sub(/」.*/, ""); print "默认", $0 }
    /^\|/ && NF == 6 {
      gsub(/[[:space:]]/, "")
      if ($2 != "任务模式" && $2 !~ /^-+$/) print $2, $3, $4, $5
    }
  ' "$rules" | LC_ALL=C sort > "$TMP_ROOT/roles.actual"
  diff -u "$TMP_ROOT/roles.expected" "$TMP_ROOT/roles.actual" ||
    fail "T16: incorrect default or role assignments in $rules"
done
pass "Installed rules and standalone skills agree on all three role assignments"

# 17. brainstorm stays read-only by default and keeps the CLI read-only flags verified in its adapter table.
bs_dir="$TMP_ROOT/t13/brainstorm/brainstorm"
grep -Fq "name: brainstorm" "$bs_dir/SKILL.md" || fail "T17: brainstorm frontmatter name missing"
for flag in "-s read-only" "-c sandbox_mode=read-only" "sandbox: read-only" "--mode plan"; do
  grep -Fq -- "$flag" "$bs_dir/references/cli-adapters.md" || fail "T17: adapter table missing '$flag'"
done
grep -Fq "不需要也不允许加 \`--dangerously-*\`" "$bs_dir/references/cli-adapters.md" ||
  fail "T17: adapter table must forbid sandbox bypass flags"
grep -Fq "不由主会话扮演参与者" "$bs_dir/SKILL.md" || fail "T17: brainstorm must forbid main-session role-play fallback"
grep -Fq "docs/brainstorms/" "$bs_dir/SKILL.md" || fail "T17: brainstorm save path missing"
pass "brainstorm keeps read-only CLI flags, no role-play fallback and explicit save path"


legacy="$TMP_ROOT/legacy"
bash "$INSTALL_SH" --target "$legacy" --mode copy --skill task-handoff --skill task-implement --skill task-review-loop >/dev/null
for skill in $task_skills; do
  [ -s "$legacy/$skill/SKILL.md" ] || fail "missing $skill"
done
[ ! -e "$legacy/task-check" ] || fail "task-check should be optional"
pass "Explicit legacy selection stays independent"

# Updating a block must preserve the bytes after it, including an unterminated last line.
rules="$TMP_ROOT/preserve tail.md"
printf 'before\r\n<!-- fish-996:task-handoff-rules:begin -->\r\nold\r\n<!-- fish-996:task-handoff-rules:end -->\r\nafter\t ' >"$rules"
{
  printf 'before\r\n'
  awk '{ printf "%s\r\n", $0 }' "$t1_dir/snippet_block.md"
  printf 'after\t '
} >"$TMP_ROOT/expected bytes"
for round in 1 2; do
  bash "$INSTALL_SH" --with-rules "$rules" --update-rules >/dev/null
  cmp -s "$TMP_ROOT/expected bytes" "$rules" || fail "block refresh changed surrounding bytes on update $round"
done
pass "Mixed rule files keep their exact prefix and unterminated suffix"

for term in 'task-batch' '按批' '独立' '暂停' '检查点' '正式复审' '单批'; do
  grep -Fq "$term" "$t1_dir/generated.md" || fail "missing installed workflow instruction $term"
done
pass "Managed rules distinguish single tasks, batch checkpoints and formal review"

for example in single multi; do
  cmd="python3 -I -B tests/test-batch.py Lifecycle.test_readme_$example -v"
  grep -Fxq "$cmd" "$REPO_ROOT/README.md" || fail "missing README example $example"
  (cd "$REPO_ROOT" && python3 -I -B tests/test-batch.py "Lifecycle.test_readme_$example" -v)
  pass "README $example example works in an isolated Git project"
done

echo "ALL $PASS_COUNT TESTS PASSED"
