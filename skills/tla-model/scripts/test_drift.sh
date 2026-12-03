#!/usr/bin/env bash
# Self-test for drift.py on a throwaway git repository. Needs uv and git. Exits 1 on any FAIL.
set -uo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
drift="$here/drift.py"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT

fail=0
expect() { # expect <exit> <grep pattern> <label> -- cmd...
  local want=$1 pat=$2 label=$3; shift 4
  "$@" >"$work/out" 2>&1; local got=$?
  if [[ $got -ne $want ]] || ! grep -qE "$pat" "$work/out"; then
    echo "FAIL $label: exit $got (want $want), pattern '$pat'"; sed 's/^/  /' "$work/out"; fail=1
  else
    echo "ok   $label"
  fi
}

repo="$work/repo"
mkdir -p "$repo/p" "$repo/spec"
git -C "$repo" init -q && git -C "$repo" config user.email t@t && git -C "$repo" config user.name t
cat >"$repo/p/a.go" <<'EOF'
package p

// Timeout is how long we wait.
const Timeout = 5

func Keep(x int) int {
	// original comment
	return x + 1
}

func Body(x int) int {
	return x + 1
}

func Query() string {
	return "SELECT a FROM t WHERE s = 1"
}

func Gone() {}
EOF
cat >"$repo/p/b.rs" <<'EOF'
impl Queue {
    pub fn climb(&self) -> u32 { let s = format!("{}", r#"}"#); 1 }
}

async fn finish(tx: &mut Tx) {
    sqlx::query("UPDATE jobs SET state=$1 WHERE id=$2").execute(tx).await;
}
EOF
printf 'p/a.go\np/b.rs\n' >"$repo/spec/paths"
git -C "$repo" add -A && git -C "$repo" commit -qm base
base=$(git -C "$repo" rev-parse HEAD)
{ echo "rev=$base"; cat "$repo/spec/paths"; } >"$repo/spec/MODELED"
cat >"$repo/spec/modeling-brief.md" <<'EOF'
| Commit | `p/a.go:11-13` | guard `:15-17` | see `PLAN.md:3` then `:19` |
| Queue | `p/b.rs:2` | the PR `p/a.go:6-9` is skipped |
EOF

expect 0 'p/a.go::Body   # cited at 11-13' 'suggest maps a file:line citation to its function' -- \
  "$drift" suggest "$repo/spec"
expect 0 'p/a.go::Query   # CONFIRM: only bare citations' 'a bare :N is marked CONFIRM' -- \
  "$drift" suggest "$repo/spec"
expect 0 'skipped \(cites a PR head\)' 'a citation after "PR" is skipped' -- "$drift" suggest "$repo/spec"
if "$drift" suggest "$repo/spec" 2>/dev/null | grep -q 'a.go::Gone'; then
  echo "FAIL a bare :N after a non-code file is attributed to the earlier code file"; fail=1
else
  echo "ok   a citation of a non-code file ends the run of bare citations"
fi
expect 0 'p/b.rs::Queue::climb' 'a Rust method is named by its impl type' -- "$drift" suggest "$repo/spec"

printf 'p/a.go::Keep\np/a.go::Body\np/a.go::Query\np/a.go::Gone\np/a.go::Timeout\np/b.rs::Queue::climb\np/b.rs::finish\n' \
  >"$repo/spec/SYMBOLS"
expect 0 '7 same' 'nothing changed: exit 0' -- "$drift" check "$repo/spec"

python3 - "$repo" <<'EOF'
import pathlib, sys
r = pathlib.Path(sys.argv[1])
a = r / "p/a.go"; s = a.read_text()
s = s.replace("// original comment", "// a rewritten comment\n\t// over two lines")
s = s.replace("func Body(x int) int {\n\treturn x + 1", "func Body(x int) int {\n\treturn x + 2")
s = s.replace("WHERE s = 1", "WHERE s = 2").replace("func Gone() {}", "func Renamed() {}")
a.write_text(s.replace("package p\n", "package p\n\n// a new line moves everything down\n", 1))
b = r / "p/b.rs"; t = b.read_text()
b.write_text(t.replace("1 }\n}", "2 }\n}").replace("WHERE id=$2", "WHERE id=$2 AND state <> 'done'"))
EOF
git -C "$repo" commit -qam change
expect 1 'changed +p/a.go::Body' 'a body change is changed' -- "$drift" check "$repo/spec"
expect 1 'changed +p/a.go::Query' 'a Go string literal change is changed' -- "$drift" check "$repo/spec"
expect 1 'changed +p/b.rs::finish' 'a Rust SQL string change is changed' -- "$drift" check "$repo/spec"
expect 1 'changed +p/b.rs::Queue::climb' 'braces inside a raw string do not end the method' -- "$drift" check "$repo/spec"
expect 1 'gone +p/a.go::Gone' 'a renamed function is gone' -- "$drift" check "$repo/spec"
expect 1 '4 changed, 1 gone, 2 same' 'comment edits and moved lines are same (Keep, Timeout)' -- "$drift" check "$repo/spec"
expect 3 'no MODELED and SYMBOLS' 'a spec dir without the files is a usage error' -- "$drift" check "$work"

exit $fail
