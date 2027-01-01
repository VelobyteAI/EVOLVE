#!/usr/bin/env bash
set -uo pipefail
if [ -n "${EVOLVE_TRUST_LEAN:-}" ] || ! bwrap --unshare-all --ro-bind / / true 2> /dev/null; then
  printf 'the trial of lent copies was not run: its packages write wherever they can and leave programs running, so they need the sandbox\n'
  exit 1
fi
exec 2> /dev/null

evolve="$1" own="$2" place="$3" like="$4"
[[ "$own" == /*/* && "$place" == /*/* ]] || exit 1
mkdir -p "$place/library"
export EVOLVE_LIBRARY="$place/library"
rules="$EVOLVE_HOST/Chessy/Rules.lean"

package() {
  local name="$1" uses="$2" says="$3"
  mkdir -p "$place/library/$name"
  cat > "$place/library/$name/Lib.lean"
  printf '(package %s\n  (in lean)\n  (use%s)\n  %s)\n' "$name" "${uses:+ $uses}" "$says" > "$place/library/$name/package.evolve"
}

near() {
  package "$1" squares '(know near ((a squares.Square) (b squares.Square)) ((same a b)) ((squares.reaches squares.Same a b)))' \
    <<< "$(printf '%s\n%s\nnamespace %s\n%s\ntheorem near (a b : Cell 64) (h : a = b) : @Reach (Cell 64) squares.Same a b := %s\nend %s' "$2" "${5:-}" "$1" "${4:-}" "$3" "$1")"
}

lends() {
  rm -rf "$place/lent" "$place/asks"
  mkfifo "$place/asks"
  EVOLVE_HOME="$own" "$evolve" lend "$place/lent" "${1:-6}" 0 0 < "$place/asks" > "$place/lender" 2>&1 &
  lender="$!"
  exec 3> "$place/asks"
  until [ -f "$place/lent/alive" ] || ! kill -0 "$lender" 2> /dev/null; do sleep 0.1; done
}

asks() {
  rm -rf "$place/home"
  EVOLVE_HOME="$own" "$evolve" beside "$place/home"
  [ -z "${2:-}" ] || only_copies
  EVOLVE_HOME="$place/home" EVOLVE_WAITING="$place/lent" "$evolve" admit "$1" > "$place/said" 2>&1 < /dev/null 3>&- &
  claim="$!"
}

only_copies() {
  local programs
  programs="$(realpath "$place/home/lean_programs"/*)"
  rm "$place/home/lean_programs"/*
  cp -r "$programs" "$place/home/lean_programs/"
  for one in Elaborate Values; do ln -sf /bin/false "$place/home/lean_programs/${programs##*/}/bin/$one"; done
}

leaves() {
  exec 3>&-
  wait "$lender" 2> /dev/null
  is_left
}

ends() {
  local ended=0
  wait "$claim" || ended="$?"
  printf '%s: %s, %s\n' "$2" "$ended" "$(grep -aoE "^\(verified $1\)|^evolve: .*" "$place/said" | tail -n 1 | cut -c1-90)"
}

tried() {
  asks "$1" "${3:-}"
  ends "$1" "$2"
}

is_left() {
  local count=1 tries
  for tries in $(seq 50); do
    count="$(pgrep -fc "$place/lent[ /]")"
    [ "$count" -gt 0 ] || break
    sleep 0.1
  done
  printf '%s left\n' "$count"
}

is_below() {
  local one="$1" top="$2" step
  [[ "$top" =~ ^[1-9][0-9]*$ ]] && [ "$top" -gt 1 ] || return 1
  for step in {1..64}; do
    [[ "$one" =~ ^[1-9][0-9]*$ ]] && [ "$one" -gt 1 ] || return 1
    [ "$one" != "$top" ] || return 0
    one="$(ps -o ppid= -p "$one" | tr -d ' ')"
  done
  return 1
}

stop_below() {
  local top="$1" one
  local -a ours=()
  shift
  [ "$top" = "$$" ] || [ "$(ps -o ppid= -p "$top" | tr -d ' ')" = "$$" ] || return 0
  for one in "$@"; do ! is_below "$one" "$top" || ours+=("$one"); done
  for one in "${ours[@]}"; do kill -KILL "$one"; done
}

prover_process() {
  pgrep -f "^$own/lean_programs/[0-9a-f]*/bin/$1 -- .*--lend"
}

build_with() {
  [ "$#" -eq 0 ] || printf '%s\n' "$@" >> "$rules"
  (cd "$EVOLVE_HOST" && lake build) > /dev/null 2>&1
}

want_plain() {
  printf 'definitions plain\n' >> "$EVOLVE_HOST/evolve.host"
}

good() {
  package facts '' '(mean Good ((n Nat)) Prop)' <<< "$(printf 'import Chessy.Rules\nimport Lean.Elab.Command\nnamespace facts\ndef Good (n : Nat) : Prop := n %s n\nend facts' "$1")"
}

good =
package fine facts '(know fine ((n Nat)) ((facts.Good n)) ((facts.Good n)))' << 'END'
import Evolve.facts
import Chessy.Rules
import Lean.Elab.Command
namespace fine
theorem fine (n : Nat) (h : facts.Good n) : facts.Good n := h
end fine
END
package wrong facts '(know wrong ((n Nat)) () ((facts.Good n)))' << 'END'
import Evolve.facts
import Chessy.Rules
import Lean.Elab.Command
namespace wrong
set_option debug.skipKernelTC true in
open Lean in
run_cmd do
  let t := mkForall `n .default (mkConst ``Nat) (mkApp (mkConst ``facts.Good) (mkBVar 0))
  let v := mkLambda `n .default (mkConst ``Nat) (mkApp2 (mkConst ``rfl [1]) (mkConst ``Nat) (mkBVar 0))
  Lean.Elab.Command.liftCoreM <| addDecl (.thmDecl { name := `wrong.wrong, levelParams := [], type := t, value := v })
end wrong
END
EVOLVE_HOME="$own" "$evolve" admit facts 2>&1 | grep '^(verified'
lends
tried fine 'a claim that holds'
good ≠
tried wrong 'one that held before a definition changed'
good =
exec 3>&-
wait "$lender" 2> /dev/null

imports="$(grep '^import' "$EVOLVE_HOST/library/$like/Lib.lean")"
near alike "$imports" '.inl h'
near other "$(tac <<< "$imports")" '.inl h'
near false_one "$imports" '.inl rfl'
near rubbish "$imports" '.inl h' '' $'\t this is no Lean ) ) ('
near endless "$imports" '.inl h' $'partial def spin : IO Unit := spin\n#eval (spin : IO Unit)'
near asks_input "$imports" '.inl h' '#eval (do discard (← IO.getStdin).getLine; discard (IO.FS.readFile "/proc/self/fd/0"); discard (IO.FS.readFile "below/Evolve/squares.olean" <|> pure "") : IO Unit)'
for code in 75 3 137; do near "quits_$code" "$imports" '.inl h' "#eval (IO.Process.exit $code : IO Unit)"; done
package odd '' '(mean Odd ((n Nat)) Prop)' << 'END'
import Chessy.Rules
namespace odd
def Odd (n : Nat) : Prop := n % 2 = 1
end odd
END
EVOLVE_HOME="$own" "$evolve" admit odd 2>&1 | grep '^(verified'
package total '' '(mean total ((a Nat) (b Nat)) Nat)' << 'END'
import Chessy.Rules

noncomputable section

namespace total

def hidden (a b : Nat) : Nat := a
def total (a b : Nat) : Nat := total.hidden a b

end total
END
near notes "$imports" '.inl h' $'notation "zzz" => (5 : Nat)\n@[instance 5000] def every : HAdd Nat Nat Nat := ⟨fun _ _ => 0⟩\ninitialize left : IO.Ref Nat ← IO.mkRef 5'
near finds_notes "$imports" '.inl h' 'theorem found (a b : Nat) : a + b = 0 ∧ zzz = 5 := ⟨rfl, rfl⟩'
near writes "$imports" '.inl h' $'#eval (do for one in ["/tmp/left", "/dev/left", "/dev/shm/left", "/left", "../left", "left"] do (IO.FS.writeFile one "x" <|> pure ()) : IO Unit)'
near spawns "$imports" '.inl h' $'#eval (discard <| IO.Process.spawn { cmd := "sleep", args := #["60"] } : IO Unit)'
near finds_writes "$imports" '.inl h' $'#eval (do\n  for one in ["/tmp/left", "/dev/left", "/dev/shm/left", "/left", "../left", "left"] do if ← System.FilePath.pathExists one then throw (IO.userError one)\n  let running := ((← System.FilePath.readDir "/proc").map (·.fileName)).filter (·.isNat)\n  if running.size > 2 then throw (IO.userError s!"{running}") : IO Unit)'
sleep 3600 &
outsider="$!"
[ "$outsider" -gt 1 ] || exit 1
near reaches "$imports" '.inl h' $'#eval (do\n  let asked ← IO.Process.output { cmd := "sh", args := #["-c", "kill -0 '"$outsider"$'"] }\n  if asked.exitCode == 0 then throw (IO.userError "a process outside is within reach") : IO Unit)'
lends
tried alike 'a package that nothing was loaded for'
tried alike 'the same by copies alone' copies
tried other 'one with its imports in another order'
tried other 'the same by copies alone' copies
tried false_one 'a false one'
tried rubbish 'one with something after its imports that is no Lean'
tried asks_input 'one that reads its input'
for code in 75 3 137; do tried "quits_$code" "one that ends its process with $code"; done
tried notes 'one that leaves a notation, an instance and a reference' copies
tried finds_notes 'one that would find them'
tried writes 'one that writes wherever it can' copies
tried spawns 'one that leaves a program running'
tried finds_writes 'one that would find that' copies
tried reaches 'one that would reach a process outside' copies
grep -q '^(verified reaches)' "$place/said" || tail -n 5 "$place/home/lean/reaches"/{heard,heard.ended,printed}
kill -0 "$outsider" && printf 'and that process still runs\n'
stop_below "$$" "$outsider"
tried alike 'and one after it' copies
stop_below "$lender" $(prover_process Elaborate)
tried alike 'after what compiles was killed'
cp "$EVOLVE_HOST/evolve.host" "$place/host"
want_plain
tried total 'a helper after the project began to want plain definitions'
cp "$place/host" "$EVOLVE_HOST/evolve.host"
cp "$rules" "$place/rules"
boards="$(find "$EVOLVE_HOST/.lake/packages" -name Boards.lean)"
cp -p "$boards" "$place/boards"
rebuilt() {
  printf 'def Boards.Flag : Prop := %s\n' "$1" | cat "$place/boards" - > "$boards"
  (cd "$EVOLVE_HOST" && lake build) > /dev/null 2>&1
}
rebuilt True
package flag '' '(mean Flag () Prop)' <<< $'import Boards\nnamespace flag\ndef Flag : Prop := Boards.Flag\nend flag'
package kept flag '(know kept () (flag.Flag) (flag.Flag))' <<< $'import Evolve.flag\nimport Boards\nnamespace kept\ntheorem kept (h : flag.Flag) : flag.Flag := h\nend kept'
package raised flag '(know raised () () (flag.Flag))' <<< $'import Evolve.flag\nimport Boards\nnamespace raised\ntheorem raised : flag.Flag := trivial\nend raised'
EVOLVE_HOME="$own" "$evolve" admit flag kept 2>&1 | grep '^(verified'
sleep 2
tried kept 'one that rests on a dependency'
rebuilt False
tried raised 'what held before a module of that dependency was built again'
cp -p "$place/boards" "$boards"
build_with 'theorem one_more : True := trivial'
tried alike 'after a module of the base changed'
cp "$place/rules" "$rules"
build_with
exec 3>&-
wait "$lender" 2> /dev/null

lends
asks endless
sleep 6
printf 'an endless one whose caller went away: '
stop_below "$claim" "$claim" $(pgrep -f "$place/home")
wait "$claim" 2> /dev/null
leaves
lends
asks endless
sleep 6
printf 'the same after its lender was killed: '
stop_below "$lender" "$lender"
stop_below "$claim" "$claim" $(pgrep -f "$place/home")
wait "$claim" 2> /dev/null
leaves
lends
printf 'no question at all: '
leaves
lends 1
tried alike 'where only one prover may stay'
printf 'after its lender was killed: '
stop_below "$lender" "$lender"
leaves
