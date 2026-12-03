#!/bin/bash
# tests/flow.sh: what is left of install.sh's own flow once steps 6 to 14 moved to alta-bootstrap install
# (lib/alta_machine.py, tested by tests/test_bootstrap_machine.py): the progress total, die(), the sudo keepalive, the
# PATH check and the hand-over (exec alta-bootstrap install with the install state, never the Telegram token), run as
# slices of the real install.sh against a temp HOME and fakes. No network, no sudo, nothing written outside the temp dir.
set -u
cd "$(dirname "$0")/../.." || exit 1
SRC="$PWD/install.sh"
MACHINE="$PWD/lib/alta_machine.py"
fail=0; pass=0
ok()  { printf 'OK   %s\n' "$*"; pass=$((pass + 1)); }
bad() { printf 'FAIL %s\n' "$*"; fail=$((fail + 1)); }
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT

slice() { awk -v a="$1" -v b="$2" 'index($0,a)==1{f=1} index($0,b)==1{f=0} f' "$SRC"; }
bash -n "$SRC" && ok "install.sh parses (bash -n)" || bad "install.sh does not parse"

# Helpers and banner pieces the slices use, taken from install.sh itself
{
  echo 'set -u; set -o pipefail'
  echo 'LOG="$HOME/test.log"'
  slice "c_blue=" '# Idempotent block'
} > "$TMP/prelude.sh"
grep -q '^die()' "$TMP/prelude.sh" && ok "slice helpers found" || bad "slice helpers empty (section markers moved?)"

{ cat "$TMP/prelude.sh"; echo 'step "a step"; die "boom"'; } > "$TMP/die.sh"
out="$(HOME="$TMP" bash "$TMP/die.sh" 2>&1)"; rc=$?
[ "$rc" = 1 ] && grep -q 'FAIL.*boom' <<<"$out" && grep -q 'run the same command again' <<<"$out" && grep -q "Log: $TMP/test.log" <<<"$out" \
  && grep -q '\[01\] a step' <<<"$out" && ok "die(): FAIL line + re-run hint + log path, numbered step" || { bad "die"; echo "$out"; }

# --- progress bar in Alta.app: STEP_TOTAL = install.sh's step() calls + alta_machine's o.step("R..") calls
n_sh="$(grep -cE '(^|[;)] *| )step "' "$SRC")"; n_py="$(grep -cE '\.step\("R[0-9]+"' "$MACHINE")"
t_steps="$(sed -n 's/.*STEP_TOTAL=\([0-9]*\).*/\1/p' "$SRC" | head -1)"
[ "$((n_sh + n_py))" = "$t_steps" ] && ok "progress: STEP_TOTAL=$t_steps = $n_sh step() in install.sh + $n_py in alta_machine" \
  || bad "STEP_TOTAL=$t_steps but $n_sh + $n_py step() calls"

# --- rc18: password once (Homebrew must not reset the sudo timestamp), keepalive safe under curl | bash ---
pre="$(slice '# ---------- 0. Preflight' '# ---------- 1.')"
printf '%s\n' "$pre" | grep -q '^export HOMEBREW_SUDO_CHECKED=1$' \
  && [ "$(printf '%s\n' "$pre" | grep -n 'sudo -v' | head -n1 | cut -d: -f1)" -lt "$(printf '%s\n' "$pre" | grep -n '^export HOMEBREW_SUDO_CHECKED=1$' | cut -d: -f1)" ] \
  && ok "sudo: HOMEBREW_SUDO_CHECKED=1 exported after sudo -v, before any brew (no second password at the Tailscale .pkg)" \
  || bad "sudo: HOMEBREW_SUDO_CHECKED=1 missing or before sudo -v"
printf '%s\n' "$pre" | grep -q 'while kill -0 "\$\$" 2>/dev/null; do sudo -n true; sleep 50; done ) </dev/null >/dev/null 2>&1 &' \
  && grep -q '^trap install_cleanup EXIT$' "$SRC" \
  && grep '^install_cleanup()' "$SRC" | grep -q 'welcome_stop;.*kill "$SUDO_KEEPALIVE"' \
  && grep -q 'ALTA_SUDO_KEEPALIVE="${SUDO_KEEPALIVE:-}"' "$SRC" \
  && ok "sudo keepalive: never prompts (-n), detached from stdin and the log, killed on exit (handed to alta-bootstrap install)" \
  || bad "sudo keepalive line changed"

# --- card 06b6a2a6: unsearchable PATH directories detected; /usr/local(/bin) repaired with sudo chmod 755 ---
{ cat "$TMP/prelude.sh"; slice 'path_dirs_unsearchable() {' 'pd_bad='; echo 'path_dirs_unsearchable | sed "s/^/BAD=/"'; } > "$TMP/pd.sh"
mkdir -p "$TMP/locked" "$TMP/open"; chmod 000 "$TMP/locked"
out="$(HOME="$TMP" PATH="$TMP/locked:$TMP/open:/usr/bin:/bin" bash "$TMP/pd.sh" 2>&1)"
chmod 755 "$TMP/locked"
grep -q "BAD=$TMP/locked" <<<"$out" && ! grep -q "BAD=$TMP/open" <<<"$out" && ok "PATH check: a 000 directory in PATH is reported, a normal one is not" || { bad "PATH check"; echo "$out"; }
grep -q 'sudo chmod 755 "\$d"' <<<"$(slice '# ---------- 5b.' '# ---------- 9.')" \
  && grep -q 'vline("PATH directories searchable"' "$MACHINE" \
  && ok "PATH check: /usr/local(/bin) repaired with sudo chmod 755 after the Apps step, and re-checked in Verification" || bad "PATH repair wiring"

# --- hand-over: install.sh ends by exec'ing alta-bootstrap install (same PID) with the install state, no token ---
H="$TMP/handover"; mkdir -p "$H/bin" "$H/py/bin" "$H/engine/scripts/install" "$H/engine/lib"
printf '#!/bin/bash\n[ "$1" = --prefix ] && { echo "%s"; exit 0; }\nexit 1\n' "$H/py" > "$H/bin/brew"
cat > "$H/py/bin/python3.13" <<'EOF'
#!/bin/bash
echo "PID=$$ ARGS=$* TOKEN=${TELEGRAM_BOT_TOKEN:-unset} STEP=$ALTA_INSTALL_STEP/$ALTA_INSTALL_STEP_TOTAL KEEP=$ALTA_SUDO_KEEPALIVE LOG=$ALTA_INSTALL_LOG DIR=$ALTA_ENGINE_DIR WITH=$ALTA_WITH ENGINE_OK=$ALTA_INSTALL_ENGINE_OK"
EOF
chmod +x "$H/bin/brew" "$H/py/bin/python3.13"
touch "$H/engine/scripts/install/alta-bootstrap" "$H/engine/lib/alta_machine.py"
{ cat "$TMP/prelude.sh"
  echo 'ENGINE_DIR="$FAKE_ENGINE"; ENGINE_OK=1; ENGINE_SHA=""; ENGINE_URL=u; STEP_N=9; T0=$SECONDS; WARNINGS=""'
  echo 'WELCOME_TMP=""; WELCOME_PID=""; WELCOME_PY=""; WELCOME_STARTED=0; ANSWERS_IMPORTED=0; ANSWERS_WORKFLOWS=""; WORKFLOW_SELECTION="sunrise"'
  echo 'SUDO_KEEPALIVE=4242; TELEGRAM_BOT_TOKEN=FAKE_TG_TOKEN; export TELEGRAM_BOT_TOKEN; echo "SHELL_PID=$$"'
  slice '# ---------- Hand-over' '}'
} > "$TMP/ho.sh"
grep -q '^exec "\$PY" "\$BOOTSTRAP" install </dev/null$' "$TMP/ho.sh" && ok "hand-over slice found (exec alta-bootstrap install)" || bad "hand-over slice"
out="$(HOME="$TMP" PATH="$H/bin:/usr/bin:/bin" FAKE_ENGINE="$H/engine" bash "$TMP/ho.sh" 2>&1)"
spid="$(sed -n 's/^SHELL_PID=//p' <<<"$out")"
grep -q "^PID=$spid ARGS=$H/engine/scripts/install/alta-bootstrap install TOKEN=unset STEP=9/24 KEEP=4242 LOG=$TMP/test.log DIR=$H/engine WITH=sunrise ENGINE_OK=1$" <<<"$out" \
  && ok "hand-over: same PID (exec), install state exported, the Telegram token not inherited" || { bad "hand-over"; echo "$out"; }
trash_lib() { mv "$H/engine/lib/alta_machine.py" "$H/alta_machine.py.off"; }
trash_lib
out="$(HOME="$TMP" PATH="$H/bin:/usr/bin:/bin" FAKE_ENGINE="$H/engine" bash "$TMP/ho.sh" 2>&1)"; rc=$?
[ "$rc" = 1 ] && grep -q 'predates this installer' <<<"$out" && ! grep -q '^PID=' <<<"$out" \
  && ok "hand-over: an Engine without lib/alta_machine.py stops with a clear message" || { bad "hand-over old engine"; echo "$out"; }
mv "$H/alta_machine.py.off" "$H/engine/lib/alta_machine.py"
[ "$(grep -n '^sudo -v' "$SRC" | head -1 | cut -d: -f1)" -lt "$(grep -n '^exec "\$PY" "\$BOOTSTRAP" install' "$SRC" | cut -d: -f1)" ] \
  && ! grep -qE '^step "(Claude Code|OpenClaw|Telegram|Verification)' "$SRC" \
  && ok "install.sh: the password before the hand-over; Claude Code, OpenClaw, Telegram and Verification are alta-bootstrap's" \
  || bad "install.sh order or leftover steps"

echo "flow: $pass passed, $fail failed"
[ "$fail" = 0 ]
