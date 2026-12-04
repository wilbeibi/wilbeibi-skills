#!/usr/bin/env bash
# Self-test for tlc.py against examples/MiniLock. Parser cases need only uv; the rest need everystate
# (see tlc.py) and print SKIP when it is missing. Exits 1 on any FAIL.
set -uo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
tlc="$here/tlc.py"
ex="$here/../examples"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
export XDG_STATE_HOME="$work/state"  # run records go here, not into the user's log
# Kept results and the search queue go to a scratch cache too.
export XDG_CACHE_HOME="$work/cache"
unset TLA_MODEL_BUDGET TLA_MODEL_FRESH TLA_MODEL_NO_QUEUE
runs="$XDG_STATE_HOME/tla-model/runs.jsonl"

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

# Parser checks need no checker. A zero exit without a verdict (truncated output, a broken wrapper) is not clean.
parse() { uv run -q --no-project --python '>=3.10' python -c \
  "import runpy, sys; p = runpy.run_path(sys.argv[1])['parse']; out = sys.argv[2]; $1" "$tlc" "$2"; }
expect 0 '^incomplete$' 'zero exit without a verdict is incomplete' -- parse "print(p(out, 0)['kind'])" ''

# Run records: every line one JSON object; print the line count and the given keys of the last one.
last_run() { python3 -c 'import json, sys
rows = [json.loads(l) for l in open(sys.argv[1])]
print(" ".join([f"lines={len(rows)}"] + [f"{k}={rows[-1][k]}" for k in sys.argv[2:]]))' "$runs" "$@"; }
lacks() { if grep -qF -- "$1" "$runs"; then echo "run log holds $1"; return 1; fi; echo absent; }
expect 3 'No such file' 'missing trace log' -- "$tlc" trace "$ex/MiniLock.tla" -c "$ex/MiniLock.cfg" "$work/canary-7f3a.jsonl"
expect 0 '^lines=1 cmd=trace exit=3 verdict=setup$' 'setup error recorded' -- last_run cmd exit verdict
expect 0 absent 'run record holds no path' -- lacks canary-7f3a
: >"$work/notadir"
expect 3 'No such file' 'unwritable run log changes neither output nor exit' -- env XDG_STATE_HOME="$work/notadir" \
  "$tlc" trace "$ex/MiniLock.tla" -c "$ex/MiniLock.cfg" "$work/none.jsonl"

# Tracer fields decide what the skill keeps: a step's effect, the cfg's shape (MiniLock.cfg: three
# invariants, deadlock on), the bundled-example flag, and a session hash that never holds the raw id.
expect 0 '^step 3: changed, recorded in ' 'step says the row was written' -- env TLA_MODEL_SESSION=sess-5c1e "$tlc" step 3 changed
expect 0 '^lines=2 cmd=step step=3 verdict=changed session=[0-9a-f]{8}$' 'step row' -- last_run cmd step verdict session
expect 0 absent 'run record holds no raw session id' -- lacks sess-5c1e
"$tlc" check "$ex/MiniLock.tla" -c "$ex/MiniLock.cfg" >/dev/null 2>&1
expect 0 "^lines=3 example=True cfg=\{'invariants': 3, 'properties': 0, 'deadlock': True, 'constraint': False, 'symmetry': False\}$" \
  'check records the cfg shape and the example flag' -- last_run example cfg
expect 0 absent 'cfg shape holds no invariant name' -- lacks Mutex
printf 'SPECIFICATION Spec\nCONSTANTS\n  Clients = {c1, c2}\n  None = None\nPROPERTY StarvationFree\nCONSTRAINT Small\nSYMMETRY Perms\nCHECK_DEADLOCK FALSE\n' >"$work/Shape.cfg"
"$tlc" check "$ex/MiniLock.tla" -c "$work/Shape.cfg" >/dev/null 2>&1
expect 0 "^lines=4 cfg=\{'invariants': 0, 'properties': 1, 'deadlock': False, 'constraint': True, 'symmetry': True\}$" \
  'cfg shape records every switch' -- last_run cfg

# A mutant runs with the expected check alone, so it must be a check the baseline ran; refused before searching.
guard=$'            /\\ lock = None\n'
expect 3 'lists no INVARIANT or PROPERTY StarvationFree' 'mutant refuses a property the cfg does not check' -- \
  "$tlc" mutant "$ex/MiniLock.tla" -c "$ex/MiniLock.cfg" --replace "$guard" '' --expect StarvationFree
printf 'SPECIFICATION Spec\nCONSTANTS\n  Clients = {c1, c2}\n  None = None\nCHECK_DEADLOCK FALSE\n' >"$work/NoDeadlock.cfg"
expect 3 'sets CHECK_DEADLOCK FALSE' 'mutant refuses deadlock when the cfg does not check it' -- \
  "$tlc" mutant "$ex/MiniLock.tla" -c "$work/NoDeadlock.cfg" --replace "$guard" '' --expect deadlock

# lint reads files only. The example names a mechanism for each fairness term; its SF is a note.
expect 0 'note: .*MiniLock.tla:43: strong fairness' 'lint: commented SF is a note, not a finding' -- "$tlc" lint "$ex"
mkdir -p "$work/lint/models" "$work/lint/.git"
printf 'Next == x\x27 = x\nSpec == Init /\\ [][Next]_x /\\ WF_x(Next)\n' >"$work/lint/A.tla"
printf 'INVARIANT TypeOK\n' >"$work/lint/models/a.cfg"
printf 'Next == TRUE\nSpec == Init /\\ WF_x(Next)\n' >"$work/lint/.git/H.tla"
expect 1 'A.tla:2: fairness term names no mechanism' 'lint: bare fairness term is a finding' -- "$tlc" lint "$work/lint"
expect 1 'no cfg checks a temporal property' 'lint: a directory with no liveness cfg' -- "$tlc" lint "$work/lint"
expect 1 '1 spec\(s\)' 'lint: hidden directories below the root are skipped' -- "$tlc" lint "$work/lint"
printf 'Next == x\x27 = x\nSpec == Init /\\ [][Next]_x\n' >"$work/lint/B.tla"
expect 1 'note: .*B.tla: no fairness here' 'lint: a spec no module gives fairness is noted' -- "$tlc" lint "$work/lint"
# A cfg written for an older spec assigns a constant the spec no longer declares; the checker ignores it.
mkdir "$work/stray"; cp "$ex"/MiniLock.* "$work/stray/"
printf 'CONSTANTS\n  Clients = {c1, c2}\n  None = None\n  Consistency <- TypeOK\nINVARIANT Mutex\n' >"$work/stray/Sub.cfg"
printf 'CONSTANTS\n  Clients = {c1, c2}\n  None = None\n  MaxRetries = 3\nINVARIANT Mutex\n' >"$work/stray/Old.cfg"
expect 1 'Old.cfg: assigns MaxRetries, which no module beside it declares' 'lint: a cfg constant no module declares' -- \
  "$tlc" lint "$work/stray"
expect 0 '^absent$' 'lint: substituting a defined operator is not a stray constant' -- \
  bash -c '"$1" lint "$2" | grep -q "Sub.cfg: assigns" && echo present || echo absent' _ "$tlc" "$work/stray"

if ! "$tlc" check "$ex/MiniLock.tla" -c "$ex/MiniLock.cfg" >"$work/out" 2>&1; then
  if grep -qE 'everystate not found' "$work/out"; then
    echo "SKIP: $(cat "$work/out")"; exit $fail
  fi
fi

expect 0 'result: clean' 'clean safety run' -- "$tlc" check "$ex/MiniLock.tla" -c "$ex/MiniLock.cfg"
# The output and the run log carry the everystate version.
expect 0 '^everystate [0-9]+\.[0-9]+\.[0-9]+$' 'version reported' -- "$tlc" check "$ex/MiniLock.tla" -c "$ex/MiniLock.cfg"
expect 0 ' verdict=clean distinct=[1-9][0-9]* fired=None everystate=everystate [0-9]' 'clean check recorded' -- last_run verdict distinct fired everystate
expect 0 'result: clean' 'clean liveness run' -- "$tlc" check "$ex/MiniLock.tla" -c "$ex/MiniLockLive.cfg"
# SYMMETRY and VIEW change what a count means: each SymToy cfg pins its distinct states in its first line.
# A count that moves means the checker reduces differently, so a factor measured before no longer holds.
for cfg in "$ex"/SymToy*.cfg; do
  pin=$(sed -nE '1s/^\\\* pinned: ([0-9]+) distinct.*/\1/p' "$cfg")
  expect 0 "^states: [0-9]+ generated, ${pin:-unpinned} distinct, 0 left" "$(basename "$cfg") keeps ${pin:-no pinned} distinct states" -- \
    "$tlc" check "$ex/SymToy.tla" -c "$cfg"
done
expect 0 'KILLED' 'guard mutant kills Mutex' -- "$tlc" mutant "$ex/MiniLock.tla" -c "$ex/MiniLock.cfg" \
  --replace $'            /\\ lock = None\n' '' --expect Mutex
expect 0 'KILLED' 'fairness mutant kills StarvationFree' -- "$tlc" mutant "$ex/MiniLock.tla" -c "$ex/MiniLockLive.cfg" \
  --replace ' /\ SF_vars(Grant(c))' '' --expect StarvationFree
expect 1 'SURVIVED' 'unrelated property does not catch weakened Mutex' -- "$tlc" mutant "$ex/MiniLock.tla" -c "$ex/MiniLock.cfg" \
  --replace '"crit"}) <= 1' '"crit"}) <= 2' --expect Consistency
expect 3 'exactly once' 'ambiguous replace rejected' -- "$tlc" mutant "$ex/MiniLock.tla" -c "$ex/MiniLock.cfg" \
  --replace 'lock = None' 'TRUE' --expect Mutex
expect 3 'MUTANT INVALID' 'unparsable mutant reported' -- "$tlc" mutant "$ex/MiniLock.tla" -c "$ex/MiniLock.cfg" \
  --replace "lock' = c"$'\n' "lock' = c +"$'\n' --expect Mutex

# Mutants copy only .tla/.cfg files, so unrelated files beside the spec are ignored.
mkdir "$work/junk"; cp "$ex"/MiniLock.* "$work/junk/"; mkdir "$work/junk/node_modules"; : >"$work/junk/big.bin"
expect 0 'KILLED' 'mutant ignores non-spec files' -- "$tlc" mutant "$work/junk/MiniLock.tla" -c "$work/junk/MiniLock.cfg" \
  --replace $'            /\\ lock = None\n' '' --expect Mutex

# The cfg lists Mutex first, which this mutant breaks first, but the mutant run checks Consistency alone.
# Without the guard: Grant(c1), Grant(c2), Release(c2) leaves lock = None while c1 is in crit.
n=$(wc -l <"$runs")
expect 0 'KILLED' 'another invariant does not stop the mutant run' -- "$tlc" mutant "$ex/MiniLock.tla" -c "$ex/MiniLock.cfg" \
  --replace "$guard" '' --expect Consistency
# Two searches, one record, from the mutant run; the --replace text stays out.
expect 0 "^lines=$((n + 1)) cmd=mutant exit=0 verdict=killed fired=Consistency$" 'mutant recorded once' -- \
  last_run cmd exit verdict fired
expect 0 absent 'run record holds no spec text' -- lacks 'lock = None'

# An MC wrapper runs the base module, so the edit lands in MiniLock.tla; the cfg sits in models/.
mkdir -p "$work/mc/models"; cp "$ex/MiniLock.tla" "$work/mc/"; cp "$ex/MiniLock.cfg" "$work/mc/models/MC.cfg"
printf -- '---- MODULE MCMiniLock ----\nEXTENDS MiniLock\n====\n' >"$work/mc/MCMiniLock.tla"
expect 0 'KILLED' 'mutant edits the base module of an MC wrapper' -- "$tlc" mutant "$work/mc/MCMiniLock.tla" \
  -c "$work/mc/models/MC.cfg" --replace $'            /\\ lock = None\n' '' --expect Mutex
# A sibling the root never loads must not take the edit, or the mutant "survives" unchanged.
printf -- '---- MODULE Other ----\nOtherGuard == TRUE\n====\n' >"$work/mc/Other.tla"
expect 3 'matched nowhere \(also in Other.tla, which it does not load\)' 'mutant ignores modules the root does not load' -- \
  "$tlc" mutant "$work/mc/MCMiniLock.tla" -c "$work/mc/models/MC.cfg" --replace 'OtherGuard == TRUE' 'OtherGuard == FALSE' --expect Mutex

# Simulation explores random behaviors, so its clean result must not read as exhaustive.
expect 0 'result: clean \(simulation, not exhaustive\)' 'simulation is not reported as exhaustive' -- \
  "$tlc" check "$ex/MiniLock.tla" -c "$ex/MiniLock.cfg" --tlc-args -simulate num=50 -depth 20

# Trace validation. `lock` takes a model value, `status` strings; the log mixes both, gives partial
# state, and reads one key of a function.
log() { printf '%s\n' "$@" >"$work/run.jsonl"; }
run_trace() { "$tlc" trace "$ex/MiniLock.tla" -c "$ex/MiniLock.cfg" "$work/run.jsonl"; }
init='{"state": {"lock": "None", "status": {"c1": "idle", "c2": "idle"}}}'
req1='{"action": "Request", "params": ["c1"], "state": {"status[c1]": "want"}, "ts": "50% %d"}'
grant1='{"action": "Grant", "params": ["c1"], "state": {"lock": "c1", "status": {"c1": "crit", "c2": "idle"}}}'
rel1='{"action": "Release", "params": ["c1"], "state": {"lock": "None"}}'
log "$init" "$req1" "$grant1" "$rel1"
expect 0 'CONFORMS: .*4 lines match' 'conforming trace' -- run_trace
log "$init" "$req1" "$grant1" '{"action": "Request", "params": ["c2"]}' "$rel1"
expect 0 'CONFORMS: .*1 constrain no state' 'trace line without state' -- run_trace
log "$init" "$req1" '{"action": "Grant", "params": ["c2"]}' "$rel1"
expect 1 'DOES NOT CONFORM: .*run.jsonl:3 \(lines 1-2 match\)' 'disabled action instance names its line' -- run_trace
log "$init" "$req1" '{"action": "Grant", "params": ["c1"], "state": {"lock": "None"}}' "$rel1"
expect 1 'run.jsonl:3 ' 'wrong state after an enabled action names its line' -- run_trace
log "$init" "$req1" "$grant1" '{"action": "Release", "params": ["c1"], "state": {"status[c1]": "crit"}}'
expect 1 'run.jsonl:4 ' 'mismatch on the last line' -- run_trace
log '{"state": {"lock": "c1"}}' "$req1"
expect 1 'run.jsonl:1$' 'mismatch on the initial state' -- run_trace
log "$init" '{"action": "Request", "params": ["c1"]}'
expect 2 'VACUITY: no step constrains state' 'trace that checks no state is vacuous' -- run_trace
log "$init" '{"action": "Request", "params": ["c9"]}'
expect 3 'error: ' 'value outside the cfg constants is an error' -- run_trace
log "$init" '{"params": ["c1"]}'
expect 3 'run.jsonl:2: .action. must name' 'step without an action' -- run_trace
log "$init" '{"action": "Request", "params": ["c1"], "state": {"lock": null}}'
expect 3 'no TLA\+ value for null' 'value with no TLA+ form' -- run_trace
log "$init" 'not json'
expect 3 'run.jsonl:2: not JSON' 'malformed line' -- run_trace
log "$init"
expect 3 'at least one step' 'trace with no steps' -- run_trace
expect 3 'No such file' 'missing log is not a mismatch' -- "$tlc" trace "$ex/MiniLock.tla" -c "$ex/MiniLock.cfg" "$work/none.jsonl"
# A constant may be assigned a model value with another name.
printf 'CONSTANTS\n  Clients = {c1, c2}\n  None = NilV\n' >"$work/Alias.cfg"
log '{"state": {"lock": "NilV"}}' "$req1" "$grant1" '{"action": "Release", "params": ["c1"], "state": {"lock": "NilV"}}'
expect 0 'CONFORMS' 'model value with another name' -- "$tlc" trace "$ex/MiniLock.tla" -c "$work/Alias.cfg" "$work/run.jsonl"
log '{"state": {"lock": "NilV"}}' "$req1" "$grant1" '{"action": "Release", "params": ["c1"], "state": {"lock": "c1"}}'
expect 1 'run.jsonl:4 ' 'wrong model value names its line' -- "$tlc" trace "$ex/MiniLock.tla" -c "$work/Alias.cfg" "$work/run.jsonl"
# Lists, booleans, integers, and state keys that are expressions.
log "$init" "$req1" '{"action": "Grant", "params": ["c1"], "state": {"<<lock, status[c1]>>": ["c1", "crit"], "lock \\in Clients": true, "Cardinality({c \\in Clients : status[c] = \"crit\"})": 1}}'
expect 0 'CONFORMS' 'list, boolean, integer, and expression key' -- run_trace
for bad in '{"<<lock, status[c1]>>": ["c1", "want"]}' '{"lock \\in Clients": false}' '{"Cardinality({c \\in Clients : status[c] = \"crit\"})": 2}'; do
  log "$init" "$req1" "{\"action\": \"Grant\", \"params\": [\"c1\"], \"state\": $bad}"
  expect 1 'run.jsonl:3 ' "wrong value in $bad" -- run_trace
done
# A string constant in the cfg does not turn the next constant's name into a model value.
mkdir "$work/str"; cp "$ex"/MiniLock.tla "$work/str/"
printf -- '---- MODULE Str ----\nEXTENDS MiniLock\nCONSTANTS Mode, Lim\n====\n' >"$work/str/Str.tla"
printf 'CONSTANTS\n  Clients = {c1, c2}\n  None = None\n  Mode = "fast"\n  Lim = 3\n' >"$work/str/Str.cfg"
log "$init" '{"action": "Request", "params": ["c1"], "state": {"<<Mode, Lim>>": ["fast", 3], "\"Lim\"": "Lim"}}'
expect 0 'CONFORMS' 'string constant in the cfg' -- "$tlc" trace "$work/str/Str.tla" -c "$work/str/Str.cfg" "$work/run.jsonl"
# An action the spec defines but Next never allows must not pass.
mkdir "$work/guard"; cp "$ex"/MiniLock.* "$work/guard/"
python3 -c 'import sys; p = sys.argv[1]; s = open(p).read(); open(p, "w").write(s.replace("Request(c) \\/ Grant(c)", "Grant(c)", 1))' "$work/guard/MiniLock.tla"
log "$init" "$req1"
expect 1 'run.jsonl:2 ' 'action outside Next does not conform' -- \
  "$tlc" trace "$work/guard/MiniLock.tla" -c "$work/guard/MiniLock.cfg" "$work/run.jsonl"

# Removing Release deadlocks the system.
cp "$ex"/MiniLock.* "$work/"
# -i.bak, not bare -i: BSD sed (macOS) takes the next argument as the backup suffix.
sed -i.bak 's|^Next == .*|Next == \\E c \\in Clients : Request(c) \\/ Grant(c)|' "$work/MiniLock.tla" && rm -f "$work/MiniLock.tla.bak"
expect 1 'result: deadlock' 'deadlock reported with trace' -- "$tlc" check "$work/MiniLock.tla" -c "$work/MiniLock.cfg"

# A spec that already fails its cfg cannot show that a mutant is caught.
expect 3 'BASELINE NOT CLEAN' 'mutant refuses a failing baseline' -- "$tlc" mutant "$work/MiniLock.tla" -c "$work/MiniLock.cfg" \
  --replace $'            /\\ lock = None\n' '' --expect Mutex

# An identical call prints the kept result instead of searching; changed code, or --fresh, searches.
mkdir "$work/keep"; cp "$ex"/MiniLock.tla "$ex"/MiniLock.cfg "$work/keep/"
keep() { "$tlc" check "$work/keep/MiniLock.tla" -c "$work/keep/MiniLock.cfg" "$@"; }
edit() { python3 -c 'import sys; p = sys.argv[1]; s = open(p).read(); assert sys.argv[2] in s; open(p, "w").write(s.replace(sys.argv[2], sys.argv[3], 1))' "$work/keep/MiniLock.tla" "$1" "$2"; }
keep >/dev/null 2>&1
expect 0 ' cached=False verdict=clean' 'first search is not cached' -- last_run cached verdict
expect 0 '^cached: identical spec, cfg, and everystate searched at ' 'identical call prints the kept result' -- keep
expect 0 ' cached=True verdict=clean distinct=[1-9]' 'kept result recorded as cached' -- last_run cached verdict distinct
searched() { if "$@" 2>&1 | grep -q -e '^cached:' -e '^queued'; then echo kept-or-queued; else echo searched; fi; }
expect 0 '^searched$' '--fresh searches again' -- searched keep --fresh
# Comments are not code: a line comment, a nested block comment, a comment-only line and a comment after
# the module leave the kept result standing, and the output says the comments changed.
edit 'Init == /\ status' $'\\* a comment line\nInit == /\\ status'
edit '/\ lock = None' '/\ lock = None  \* why (* a line comment ends at the line'
edit "lock' = c" "lock' = c (* a block (* nested *) comment *)"
printf '\n\\* after the module\n' >>"$work/keep/MiniLock.tla"
expect 0 '^cached: comments changed since that search' 'a comment-only change gets the kept result' -- keep
# A comment that moves code to another column is a code change: bulleted lists are read by column.
edit 'Next ==' '(* moved *) Next =='
expect 0 '^searched$' 'a comment that shifts code searches again' -- searched keep
# A string that holds a comment opener is code, and so is everything else. (SANY refuses a string
# that holds a line-comment marker: a backslash there must start an escape.)
edit 'Next ==' $'Mark == "(* not a comment"\nNext =='
expect 0 '^searched$' 'changed code searches again' -- searched keep
edit '"(* not a comment"' '"(* still code"'
expect 0 '^searched$' 'a string that holds a comment opener is code' -- searched keep
# A result kept before comments were left out holds whole-file hashes: it answers the unchanged file,
# and from then on a comment edit as well.
python3 -c 'import glob, hashlib, json, sys
for f in glob.glob(sys.argv[1] + "/tla-model/results/*.json"):
    k = json.load(open(f))
    if k.pop("whole", None) and list(k["own"]) == ["MiniLock.tla"]:
        k["own"] = {"MiniLock.tla": hashlib.sha256(open(sys.argv[2], "rb").read()).hexdigest()}
        json.dump(k, open(f, "w"))' "$XDG_CACHE_HOME" "$work/keep/MiniLock.tla"
expect 0 '^cached: identical spec' 'a result kept under whole-file hashes answers the unchanged file' -- keep
printf '\\* one more comment\n' >>"$work/keep/MiniLock.tla"
expect 0 '^cached: comments changed since that search' 'and is rewritten, so a comment edit keeps it' -- keep
# A mutant's baseline is a search like any other: after the check above it comes from the kept result.
expect 0 'baseline: clean on MiniLock.cfg, [0-9]+ distinct states \(cached' 'mutant reuses a kept baseline' -- \
  "$tlc" mutant "$work/keep/MiniLock.tla" -c "$work/keep/MiniLock.cfg" --replace "$guard" '' --expect Mutex
expect 0 ' cached=False verdict=killed' 'a mutant that searched is not recorded as cached' -- last_run cached verdict
# The same mutant again comes from its own kept search; another mutant of the same cfg and property does not.
expect 0 'mutant run: MiniLock.cfg with Mutex as its only check \(cached' 'a repeated mutant reuses its kept search' -- \
  "$tlc" mutant "$work/keep/MiniLock.tla" -c "$work/keep/MiniLock.cfg" --replace "$guard" '' --expect Mutex
expect 0 ' cached=True verdict=killed' 'a kept mutant is recorded as cached' -- last_run cached verdict
expect 1 'mutant run: MiniLock.cfg with Mutex as its only check$' 'another mutant of the same cfg and property searches' -- \
  "$tlc" mutant "$work/keep/MiniLock.tla" -c "$work/keep/MiniLock.cfg" --replace '"(* still code"' '"(* code"' --expect Mutex
# A result kept in one directory answers the same files in another, under the same input hash.
mkdir "$work/keep2"; cp "$work/keep/MiniLock.tla" "$work/keep/MiniLock.cfg" "$work/keep2/"
"$tlc" check "$work/keep/MiniLock.tla" -c "$work/keep/MiniLock.cfg" >/dev/null 2>&1
key1=$(last_run key)
expect 0 '^cached: ' 'identical files in another directory get the kept result' -- \
  "$tlc" check "$work/keep2/MiniLock.tla" -c "$work/keep2/MiniLock.cfg"
expect 0 "^lines=[0-9]+ cached=True ${key1#* }\$" 'a kept result keeps its input hash across directories' -- last_run cached key
# A violation is kept with its trace. One result is kept per spec name and cfg text, and the calls above
# used this name and text for another spec, so search once more first.
keep_dead() { "$tlc" check "$work/MiniLock.tla" -c "$work/MiniLock.cfg"; }
keep_dead >/dev/null 2>&1
expect 1 '^cached: ' 'kept violation keeps its exit code' -- keep_dead
expect 1 '^trace \([0-9]+ states\):' 'kept violation keeps its trace' -- keep_dead

# check names a cfg constant that no loaded module declares; the result itself is unchanged.
expect 0 'warning: Old.cfg assigns MaxRetries, which no module this search loaded declares' \
  'check warns about a stray cfg constant' -- "$tlc" check "$work/stray/MiniLock.tla" -c "$work/stray/Old.cfg"

# fired reads kept results. The deadlocking copy's kept trace fires both of its actions.
expect 0 'fired: MiniLock.tla: 2 of 2 actions in 1 trace\(s\) of 1 kept result' 'fired counts a kept trace' -- \
  "$tlc" fired "$work/MiniLock.tla" -c "$work/MiniLock.cfg"
# A trace action the list lacks means the list is wrong, so "unwitnessed" cannot be trusted.
python3 -c 'import glob, json, sys
for f in glob.glob(sys.argv[1] + "/tla-model/results/*.json"):
    k = json.load(open(f))
    if any("<Grant(" in s for s in k["result"]["trace"]):
        k["result"]["trace"] = [s.replace("<Grant(", "<Bogus(") for s in k["result"]["trace"]]
        json.dump(k, open(f, "w"))' "$XDG_CACHE_HOME"
expect 1 'traces fire Bogus, missing from the next-state list' 'fired fails when a trace action is not listed' -- \
  "$tlc" fired "$work/MiniLock.tla" -c "$work/MiniLock.cfg"
# A clean run keeps no trace, so all three of the example's actions are unwitnessed. One result is kept
# per spec name and cfg text, and the copies above share the example's, so search it again first.
"$tlc" check "$ex/MiniLock.tla" -c "$ex/MiniLock.cfg" >/dev/null 2>&1
expect 0 '^unwitnessed: Request, Grant, Release$' 'fired names actions no trace fires' -- \
  "$tlc" fired "$ex/MiniLock.tla" -c "$ex/MiniLock.cfg"
printf 'CONSTANTS\n  Clients = {c1, c2}\n  None = None\nINVARIANT TypeOK\n' >"$work/stray/Fresh.cfg"
expect 3 'not searched: Fresh.cfg' 'fired refuses a cfg with no kept result' -- \
  "$tlc" fired "$work/stray/MiniLock.tla" -c "$work/stray/Fresh.cfg"

# Steps 3-5 are read from the calls; after 50 calls of a session with no step row, check reminds once.
sess=remind-5e7a
hash=$(python3 -c 'import hashlib, sys; print(hashlib.sha256(sys.argv[1].encode()).hexdigest()[:8])' "$sess")
for _ in $(seq 50); do printf '{"cmd": "check", "session": "%s"}\n' "$hash" >>"$runs"; done
expect 0 '^step log: 50 calls since' 'the 51st call of a session with no step row reminds' -- \
  env TLA_MODEL_SESSION=$sess "$tlc" check "$ex/MiniLock.tla" -c "$ex/MiniLock.cfg"
expect 0 '^absent$' 'and only once' -- bash -c 'env TLA_MODEL_SESSION="$1" "$2" check "$3" -c "$4" 2>&1 | grep -q "^step log:" && echo present || echo absent' \
  _ "$sess" "$tlc" "$ex/MiniLock.tla" "$ex/MiniLock.cfg"

# A search with no end: the budget stops it, says nothing was verified, and records how far it got.
mkdir "$work/inf"
printf -- '---- MODULE Inf ----\nEXTENDS Naturals\nVARIABLE x\nInit == x = 0\nNext == x%s = x + 1\n====\n' "'" >"$work/inf/Inf.tla"
printf 'INIT Init\nNEXT Next\nCHECK_DEADLOCK FALSE\n' >"$work/inf/Inf.cfg"
inf() { "$tlc" check "$work/inf/Inf.tla" -c "$work/inf/Inf.cfg" "$@"; }
expect 3 'result: budget.*' 'budget stops an unfinished search' -- inf --budget 3
# The npm launcher is a node process that waits on the native binary; stopping only the launcher leaves the search running.
left() { if pgrep -f -- "$work/inf/Inf.cfg" >/dev/null; then echo "still running"; else echo gone; fi; }
expect 0 '^gone$' 'a budget stop ends the checker process' -- left
expect 0 ' exit=3 verdict=budget cached=False' 'budget stop recorded' -- last_run exit verdict cached
expect 3 'did not finish within the 3s budget' 'a budget stop is not kept as a result' -- inf --budget 3
expect 3 '^progress: 0m0[1-3]s ' 'progress goes to stderr while a search runs' -- inf --budget 3 --progress 1
expect 3 '^progress: .*rss [0-9]+\.[0-9] GB' 'a progress line shows the memory the checker holds' -- inf --budget 3 --progress 1
expect 3 'did not finish within the 2s budget' 'TLA_MODEL_BUDGET sets the default budget' -- env TLA_MODEL_BUDGET=2 "$tlc" check "$work/inf/Inf.tla" -c "$work/inf/Inf.cfg"
# A memory budget below what the checker holds at start stops it at the first measurement.
expect 3 'result: budget \(memory\)' 'the memory budget stops a search' -- inf --mem-budget 0.01 --budget 20
expect 0 ' exit=3 verdict=budget stopped=memory rss=[0-9.]+' 'a memory stop is recorded' -- last_run exit verdict stopped rss
expect 0 '^gone$' 'a memory stop ends the checker process' -- left
expect 3 'result: budget \(memory\)' 'TLA_MODEL_MEM_BUDGET sets the default memory budget' -- \
  env TLA_MODEL_MEM_BUDGET=0.01 "$tlc" check "$work/inf/Inf.tla" -c "$work/inf/Inf.cfg" --budget 20

# One search at a time: a second call waits for the first and says so; TLA_MODEL_NO_QUEUE runs beside it.
inf --budget 6 >/dev/null 2>&1 &
holder=$!
sleep 2
expect 0 '^queued 0s: another search holds this machine \(pid [0-9]+ since ' 'second search waits in the queue' -- \
  "$tlc" check "$ex/MiniLock.tla" -c "$ex/MiniLock.cfg" --fresh
expect 0 ' waited=[1-9][0-9.]* verdict=clean' 'queue wait recorded' -- last_run waited verdict
wait "$holder"
inf --budget 6 >/dev/null 2>&1 &
holder=$!
sleep 2
expect 0 '^searched$' 'TLA_MODEL_NO_QUEUE skips the queue' -- \
  searched env TLA_MODEL_NO_QUEUE=1 "$tlc" check "$ex/MiniLock.tla" -c "$ex/MiniLock.cfg" --fresh
wait "$holder"

# TLA_MODEL_SLOTS=2: a second search takes the other slot; with both held, a third waits.
inf --budget 6 >/dev/null 2>&1 &
holder=$!
sleep 2
expect 0 '^searched$' 'TLA_MODEL_SLOTS=2 runs a second search beside the first' -- \
  searched env TLA_MODEL_SLOTS=2 "$tlc" check "$ex/MiniLock.tla" -c "$ex/MiniLock.cfg" --fresh
wait "$holder"
TLA_MODEL_SLOTS=2 inf --budget 6 >/dev/null 2>&1 &
h1=$!
TLA_MODEL_SLOTS=2 inf --budget 6 >/dev/null 2>&1 &
h2=$!
sleep 2
expect 0 '^queued 0s: 2 searches hold this machine \(pid [0-9]+ since .*; pid [0-9]+ since ' \
  'with every slot held, the next search waits' -- \
  env TLA_MODEL_SLOTS=2 "$tlc" check "$ex/MiniLock.tla" -c "$ex/MiniLock.cfg" --fresh
wait "$h1" "$h2"
expect 3 'TLA_MODEL_SLOTS=0: give a whole number' 'TLA_MODEL_SLOTS must be 1 or more' -- \
  env TLA_MODEL_SLOTS=0 "$tlc" check "$ex/MiniLock.tla" -c "$ex/MiniLock.cfg" --fresh

# A caller's timeout sends a signal: the search stops and the run is still recorded.
inf --budget 0 >"$work/sig" 2>&1 &
holder=$!
sleep 3
pkill -TERM -P "$holder" 2>/dev/null || kill -TERM "$holder"
wait "$holder"
expect 0 'interrupted by signal 15' 'a signal stops the search and says so' -- cat "$work/sig"
expect 0 ' exit=3 verdict=interrupted' 'interrupted search recorded' -- last_run exit verdict
expect 0 '^gone$' 'a signal ends the checker process' -- left

exit $fail
