#!/usr/bin/env bash
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd -P)
tmp=$(mktemp -d "${TMPDIR:-/tmp}/fish996-state.XXXXXX")
trap 'rm -rf "$tmp"' EXIT
export TMPDIR="$tmp"
bash "$root/scripts/install-skills.sh" --target "$tmp/skills" --mode copy --skill task-review-loop >/dev/null
helper="$tmp/skills/task-review-loop/scripts/review-state.sh"
state() { bash "$helper" "$@"; }
fail() { echo "FAIL: $*" >&2; exit 1; }
reject() {
  local output
  if output=$(state "$@" 2>/dev/null); then fail "unexpected success: $*"; fi
  [[ -z "$output" ]] || fail 'failure emitted a usable fingerprint'
}

cd "$tmp"
reject
git init -q project
cd project
empty=$(state)
[[ "$empty" == STATE=?* && ! -f .git/index ]] || fail 'unborn state'
state --tree >/dev/null
[[ ! -f .git/index ]] || fail 'created real index'
reject --invalid
TMPDIR="$PWD" reject --tree
printf 'base\n' > tracked
printf 'ignored\n' > .gitignore
git add tracked .gitignore
git -c user.name=Fixture -c user.email=fixture@example.invalid commit -qm initial
base_state=$(state)
base_tree=$(state --tree)
git -c user.name=Fixture -c user.email=fixture@example.invalid commit -qm same-tree --allow-empty
[[ $(state) != "$base_state" && $(state --tree) != "$base_tree" ]] || fail 'missed HEAD change'
echo staged >tracked
git add tracked
echo work >tracked
special=$'-中文 \t\n file'
printf 'a\0b' > "$special"
ln -s /missing link
before=$(git hash-object .git/index)
objects=$(git count-objects)
first=$(state)
echo ignored >ignored
[[ $(state) == "$first" && $(git count-objects) == "$objects" ]] || fail 'unstable or wrote objects'
snapshot=$(state --tree)
tree=${snapshot#T_CUR=}
tree=${tree%% *}
[[ $(git show "$tree:tracked") == work ]] || fail 'working content missing'
[[ $(git rev-parse "$tree:$special") == "$(git hash-object -- "$special")" ]] || fail 'untracked path missing'
[[ $(git hash-object .git/index) == "$before" ]] || fail 'real index mutated'
[[ $(state --tree) == "$snapshot" && $(state) == "$first" ]] || fail 'snapshot not repeatable'
printf 'a\0c' > "$special"
[[ $(state) != "$first" && $(state --tree) != "$snapshot" ]] || fail 'missed untracked edit'
printf 'a\0b' > "$special"
ln -sf /another link
[[ $(state) != "$first" ]] || fail 'missed symlink change'
ln -sf /missing link
echo swap >tracked
[[ $(state) != "$first" ]] || fail 'missed worktree edit'
# Simulate a coarse filesystem clock. An equal-size rewrite has the same
# timestamp as the index, so Git must compare contents even on a later copy.
git config core.trustctime false
touch -t 200001010000 tracked
git add tracked
touch -r tracked .git/index
echo work >tracked
touch -r .git/index tracked
second=$(state --tree)
[[ "$second" == "T_CUR=$tree "* && "$second" != "$snapshot" && $(state) != "$first" ]] || fail 'missed staged-only edit'
# A failing command in the middle of the fingerprint must not yield a digest.
mkdir "$tmp/bin"
export REAL_GIT="$(command -v git)"
cat >"$tmp/bin/git" <<'EOF'
#!/usr/bin/env bash
if [[ $1 == diff ]]; then exit 42; fi
exec "$REAL_GIT" "$@"
EOF
chmod +x "$tmp/bin/git"
PATH="$tmp/bin:$PATH" reject
PATH="$tmp/bin:$PATH" reject --tree
git init -q nested
reject
echo 'PASS: installed review helper, read-only and tree snapshots, changes and failure handling'
