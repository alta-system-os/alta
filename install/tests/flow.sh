#!/bin/bash
# tests/flow.sh: what is left of install.sh's own flow once every step but Preflight, Homebrew and the Engine moved to
# alta-bootstrap install (lib/alta_machine.py, tested by tests/test_bootstrap_machine.py): the progress total, die(),
# the sudo keepalive, Homebrew's Python and git, and the hand-over (exec alta-bootstrap install with the install state, never the Telegram token), run as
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
n_sh="$(grep -cE '(^|[;)] *| )step "' "$SRC")"; n_py="$(grep -cE '\.step\("[HR][0-9]+"' "$MACHINE")"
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

# --- the machine steps live in alta-bootstrap now; Homebrew keeps only what the hand-over needs, then retries the window
hb="$(slice '# ---------- 1. Homebrew' '# ---------- 2.')"
grep -q '^for f in git python@3.13; do$' <<<"$hb" && ! grep -qE 'FORMULAE|CASKS_GUI|scutil|pmset|path_dirs_unsearchable' "$SRC" \
  && [ "$(grep -n '^answers_import' <<<"$hb" | cut -d: -f1)" -gt "$(grep -n 'brew install --quiet' <<<"$hb" | cut -d: -f1)" ] \
  && grep -q '^welcome_start' <<<"$hb" \
  && grep -q '^FORMULAE = ' "$MACHINE" && grep -q 'def h5_path_dirs' "$MACHINE" && grep -q 'vline("PATH directories searchable"' "$MACHINE" \
  && ok "Homebrew installs git and python@3.13 only, then retries the answers and the Alta window; packages, apps, name, power, PATH and folders are alta_machine's" \
  || bad "Homebrew step or moved machine steps"

# --- Linux: git and python3 from apt with sudo -n (one apt-get update), the PATH block in ~/.profile, re-written in place
L="$TMP/linux"; mkdir -p "$L/bin" "$L/home"
for c in awk cat grep touch rm printf; do ln -sf "$(command -v $c)" "$L/bin/$c"; done
printf '#!/bin/bash\necho "sudo $*" >> "$CALLS"; shift; [ "$1" = env ] && shift 2; exec "$@"\n' > "$L/bin/sudo"
printf '#!/bin/bash\necho "apt-get $*" >> "$CALLS"\n' > "$L/bin/apt-get"; chmod +x "$L/bin/sudo" "$L/bin/apt-get"
{ cat "$TMP/prelude.sh"; echo 'OS=Linux'
  slice '# Idempotent block' '# Known issues'; awk 'index($0,"linux_packages() {")==1{f=1} f{print} f&&/^}$/{exit}' "$SRC"
  echo 'printf "keep me\n" > "$HOME/.profile"; linux_packages; linux_packages; echo "BREW=$BREW_BIN"'; } > "$TMP/linux.sh"
out="$(HOME="$L/home" CALLS="$L/calls" PATH="$L/bin" /bin/bash "$TMP/linux.sh" 2>&1)"
prof="$(cat "$L/home/.profile")"
[ "$(grep -c '^sudo -n apt-get update' "$L/calls")" = 1 ] && grep -q '^sudo -n env DEBIAN_FRONTEND=noninteractive apt-get install -y -q git$' "$L/calls" \
  && grep -q 'apt-get install -y -q python3$' "$L/calls" && grep -q 'apt-get install -y -q unzip$' "$L/calls" && grep -q 'packages from apt' <<<"$out" \
  && [ "$(grep -c '>>> alta-system >>>' <<<"$prof")" = 1 ] && grep -q '^keep me$' <<<"$prof" && ! grep -q 'brew shellenv' <<<"$prof" \
  && grep -q 'PATH block written to .*/.profile' <<<"$out" \
  && ok "Linux packages: git, python3 and unzip via sudo -n apt-get (one update), PATH block once in ~/.profile, no brew line" \
  || { bad "Linux packages"; echo "$out"; cat "$L/calls"; echo "$prof"; }
grep -q 'MINGW\*|MSYS\*|CYGWIN\*) die "Windows: run this in PowerShell instead' "$SRC" && grep -q 'install.ps1 | iex' "$SRC" && grep -q '/run/systemd/system' "$SRC" \
  && ok "preflight: Windows points to WSL2, Linux needs systemd running" || bad "preflight OS cases"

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
  echo 'OS="${FAKE_OS:-Darwin}"; ENGINE_DIR="$FAKE_ENGINE"; ENGINE_OK=1; ENGINE_SHA=""; ENGINE_URL=u; STEP_N=3; T0=$SECONDS; WARNINGS=""'
  echo 'WELCOME_TMP=""; WELCOME_PID=""; WELCOME_PY=""; WELCOME_STARTED=0; ANSWERS_IMPORTED=0; ANSWERS_WORKFLOWS=""; WORKFLOW_SELECTION="sunrise"'
  echo 'SUDO_KEEPALIVE=4242; TELEGRAM_BOT_TOKEN=FAKE_TG_TOKEN; export TELEGRAM_BOT_TOKEN; echo "SHELL_PID=$$"'
  slice '# ---------- Hand-over' '}'
} > "$TMP/ho.sh"
grep -q '^exec "\$PY" "\$BOOTSTRAP" install </dev/null$' "$TMP/ho.sh" && ok "hand-over slice found (exec alta-bootstrap install)" || bad "hand-over slice"
out="$(HOME="$TMP" PATH="$H/bin:/usr/bin:/bin" FAKE_ENGINE="$H/engine" bash "$TMP/ho.sh" 2>&1)"
spid="$(sed -n 's/^SHELL_PID=//p' <<<"$out")"
grep -q "^PID=$spid ARGS=$H/engine/scripts/install/alta-bootstrap install TOKEN=unset STEP=3/24 KEEP=4242 LOG=$TMP/test.log DIR=$H/engine WITH=sunrise ENGINE_OK=1$" <<<"$out" \
  && ok "hand-over: same PID (exec), install state exported, the Telegram token not inherited" || { bad "hand-over"; echo "$out"; }
# Linux: the system python3 (3.9 or later) takes the hand-over, no Homebrew; too old a python3 stops with a clear message
mkdir -p "$H/linux"; printf '#!/bin/bash\n[ "$1" = -c ] && exit "${FAKE_PY_OLD:-0}"\n' > "$H/linux/python3"
sed -n '2p' "$H/py/bin/python3.13" >> "$H/linux/python3"; chmod +x "$H/linux/python3"
out="$(HOME="$TMP" FAKE_OS=Linux PATH="$H/linux:/usr/bin:/bin" FAKE_ENGINE="$H/engine" bash "$TMP/ho.sh" 2>&1)"
spid="$(sed -n 's/^SHELL_PID=//p' <<<"$out")"
grep -q "^PID=$spid ARGS=$H/engine/scripts/install/alta-bootstrap install TOKEN=unset STEP=3/24 " <<<"$out" || { bad "hand-over Linux"; echo "$out"; }
out2="$(HOME="$TMP" FAKE_OS=Linux FAKE_PY_OLD=1 PATH="$H/linux:/usr/bin:/bin" FAKE_ENGINE="$H/engine" bash "$TMP/ho.sh" 2>&1)"; rc=$?
[ "$rc" = 1 ] && grep -q 'Python 3.9 or later is missing' <<<"$out2" && ! grep -q '^PID=' <<<"$out2" \
  && grep -q "^PID=$spid " <<<"$out" && ok "hand-over on Linux: the system python3 (exec, same PID), too old a python3 stops" || { bad "hand-over Linux old python"; echo "$out2"; }
trash_lib() { mv "$H/engine/lib/alta_machine.py" "$H/alta_machine.py.off"; }
trash_lib
out="$(HOME="$TMP" PATH="$H/bin:/usr/bin:/bin" FAKE_ENGINE="$H/engine" bash "$TMP/ho.sh" 2>&1)"; rc=$?
[ "$rc" = 1 ] && grep -q 'predates this installer' <<<"$out" && ! grep -q '^PID=' <<<"$out" \
  && ok "hand-over: an Engine without lib/alta_machine.py stops with a clear message" || { bad "hand-over old engine"; echo "$out"; }
mv "$H/alta_machine.py.off" "$H/engine/lib/alta_machine.py"
[ "$(grep -n '^sudo -v' "$SRC" | head -1 | cut -d: -f1)" -lt "$(grep -n '^exec "\$PY" "\$BOOTSTRAP" install' "$SRC" | cut -d: -f1)" ] \
  && [ "$(grep -cE '(^|[;)] *| )step "' "$SRC")" = 3 ] \
  && ok "install.sh: the password before the hand-over; three steps of its own (Preflight, Homebrew, Alta System OS)" \
  || bad "install.sh order or leftover steps"

echo "flow: $pass passed, $fail failed"
[ "$fail" = 0 ]
