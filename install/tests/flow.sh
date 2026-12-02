#!/bin/bash
# tests/flow.sh: the owner pre-answer, the bootstrap hand-off (plan answers reused by apply) and the verification
# list of install.sh, run as slices of the real install.sh against a temp HOME, a fake alta-bootstrap and a fake
# openclaw. Prompts read /dev/tty, so each case runs under script(1), which gives it a pseudo-terminal fed from
# our stdin. No network, no sudo, nothing written outside the temp dir.
set -u
cd "$(dirname "$0")/../.." || exit 1
SRC="$PWD/install.sh"
fail=0; pass=0
ok()  { printf 'OK   %s\n' "$*"; pass=$((pass + 1)); }
bad() { printf 'FAIL %s\n' "$*"; fail=$((fail + 1)); }
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT

slice() { awk -v a="$1" -v b="$2" 'index($0,a)==1{f=1} index($0,b)==1{f=0} f' "$SRC"; }
# Helpers and banner pieces the slices use, taken from install.sh itself
{
  echo 'set -u; set -o pipefail'
  echo 'LOG="$HOME/test.log"; ENGINE_OK=1; OPENCLAW_OK=1; TG_SKIP=0; TG_GROUP=-1001234567; TG_TOKEN=FAKE_TG_TOKEN'
  echo 'gateway_up() { openclaw gateway status --require-rpc >/dev/null 2>&1; }'
  slice 'ALTA_W=53' 'alta_banner() {'
  slice "c_blue=" '# Idempotent block'
  # the saved answers (Alta window) and a cask stub that only logs: the 1Password and setup-answers cases
  slice 'ANSWERS_FILE=' '# ---------- 0. Preflight'
  # setup_wait: defined before step 12 (the Telegram step waits for the window's answers too)
  slice '# setup_wait: 0 once' '# Into OpenClaw: the token through stdin'
  echo 'ANSWERS_B64=""; install_cask() { echo "cask $1" >> "$FAKE_BOOT_LOG"; }; TTY_OK=1; WELCOME_STARTED=${FAKE_WELCOME:-0}'
} > "$TMP/prelude.sh"
slice '# ---------- 0b.' '# ---------- 1.' > "$TMP/owner.sh"
slice '# ---------- 13.' '# ---------- 14.' > "$TMP/boot.sh"
slice '# ---------- 14.' 'exit 0' > "$TMP/verify.sh"
echo 'step "a step"; die "boom"' > "$TMP/diepart.sh"
for f in owner boot verify; do [ -s "$TMP/$f.sh" ] && ok "slice $f found" || bad "slice $f is empty (section markers moved?)"; done

# Fakes: openclaw (everything answers), brew (no python@3.13 prefix: PY falls back to python3), alta-bootstrap
mkdir -p "$TMP/bin"
printf '#!/bin/bash\nexit 0\n' > "$TMP/bin/openclaw"
printf '#!/bin/bash\nexit 1\n' > "$TMP/bin/brew"
for t in git gh uv node python3.13 jq ollama ffmpeg bun gbrain claude; do
  printf '#!/bin/bash\nexit 0\n' > "$TMP/bin/$t"
done
cat > "$TMP/bin/git" <<'EOF'
#!/bin/bash
case "${3:-}" in
  config) echo https://github.com/alta-system-os/alta.git ;;
  rev-parse)
    if [ "${4:-}" = --show-toplevel ]; then (cd "$2" && pwd -P)
    else echo "${FAKE_ENGINE_HEAD:-${ALTA_ENGINE_SHA:-${FAKE_RELEASE:-}}}"; fi ;;
  status) [ "${FAKE_ENGINE_DIRTY:-0}" = 0 ] || echo ' M scripts/install/alta-bootstrap' ;;
esac
exit 0
EOF
chmod +x "$TMP/bin/"*
mkdir -p "$TMP/engine/scripts/install" "$TMP/engine/.git"
# Fake alta-bootstrap: plan asks the slug and the group on /dev/tty when not given (like the real O1), prints the
# real O1 line format; FAKE_O1=fail prints no O1 line.
cat > "$TMP/engine/scripts/install/alta-bootstrap" <<'EOF'
import os, sys
mode, args = sys.argv[1], sys.argv[2:]
def opt(n):
    return args[args.index(n) + 1] if n in args else None
with open(os.environ["FAKE_BOOT_LOG"], "a") as f:
    f.write(f"{mode} args={' '.join(args)} token={'set' if os.environ.get('TELEGRAM_BOT_TOKEN') else 'unset'} "
            f"company={os.environ.get('ALTA_BOOTSTRAP_COMPANY','')} tg={os.environ.get('ALTA_TELEGRAM_GROUP','')}\n")
if mode == "plan":
    slug, group = opt("--slug"), opt("--group")
    if opt("--answers"):   # the Alta window's setup: kept for the test to read; slug from it, group <slug>-os (hosting later)
        import json, shutil
        shutil.copy(opt("--answers"), os.path.join(os.environ["HOME"], "answers.json"))
        a = json.load(open(opt("--answers"), encoding="utf-8"))
        slug = slug or a.get("slug"); group = group or (f"{slug}-os" if a.get("hosting") == "later" else None)
    if not (slug and group):
        tin, tout = open("/dev/tty"), open("/dev/tty", "w")   # separate handles: "r+" on a tty is not seekable
    if not slug:
        tout.write("Owner slug: "); tout.flush(); slug = tin.readline().strip()
    if not group:
        tout.write(f"GitLab group [{slug}-os]: "); tout.flush(); group = tin.readline().strip() or f"{slug}-os"
    if os.environ.get("FAKE_O1") != "fail":
        print(f"  OK    O1 owner             slug {slug}, group {group} (to be recorded in O4)")
    print("== summary: 12 DIFF, 0 FAIL, 0 WARN (plan)")
    sys.exit(int(os.environ.get("FAKE_PLAN_RC", "0")))
if mode == "apply":
    sys.exit(int(os.environ.get("FAKE_APPLY_RC", "0")))
if mode == "check":
    print("== summary: 0 DIFF, 0 FAIL, 1 WARN (check)")
    sys.exit(int(os.environ.get("FAKE_CHECK_RC", "0")))
EOF

# run_case NAME INPUT PARTS... : prelude + slices under a pty fed with INPUT; output in $TMP/NAME.out
# install.sh pins the current release by default: the fake Engine checkout reports that commit
RELEASE=$(sed -n 's/^ENGINE_SHA_RELEASE="\([0-9a-f]\{40\}\)"$/\1/p' "$SRC")
[ -n "$RELEASE" ] || { echo "flow: ENGINE_SHA_RELEASE not found in install.sh"; exit 1; }
run_case() {
  local name="$1" input="$2"; shift 2
  local h="$TMP/home-$name" p; mkdir -p "$h"
  for p in "$@"; do [ "$p" != "$name" ] || { echo "run_case $name: a part cannot share the case name (it would read its own output)" >&2; exit 2; }; done
  { cat "$TMP/prelude.sh"; for p in "$@"; do cat "$TMP/$p.sh"; done
    echo 'echo "RESULT owner=${OWNER:-} group=${OWNER_GROUP:-} company=${ALTA_BOOTSTRAP_COMPANY:-}"'; } > "$TMP/$name.sh"
  # the pty drops what arrives before the child set it up: feed the answers after a short delay
  { sleep 0.6; printf '%b' "$input"; sleep "${CASE_HOLD:-0.3}"; } | env -i HOME="$h" PATH="$TMP/bin:/usr/bin:/bin" TERM=dumb \
    USER="${USER:-x}" SKIP_GUI_APPS="${CASE_GUI:-1}" ENGINE_DIR="$TMP/engine" FAKE_BOOT_LOG="$h/boot.log" FAKE_RELEASE="$RELEASE" ${CASE_ENV:-} \
    script -q /dev/null /bin/bash "$TMP/$name.sh" 2>&1 | tr -d '\r' > "$TMP/$name.out"
  [ -f "$h/boot.log" ] && cp "$h/boot.log" "$TMP/$name.boot" || : > "$TMP/$name.boot"
}
has()  { grep -q -- "$2" "$TMP/$1.out"; }
boot() { grep -q -- "$2" "$TMP/$1.boot"; }
show() { echo "--- $1.out"; tail -n 25 "$TMP/$1.out"; echo "--- $1.boot"; cat "$TMP/$1.boot"; }

# --- owner pre-answer (env only: install.sh asks no owner question itself) ---
run_case none '' owner
has none 'RESULT owner= group= company=$' && ok "no env: install.sh asks nothing about the owner" || { bad "no env"; show none; }
CASE_ENV="ALTA_OWNER=alta ALTA_BOOTSTRAP_COMPANY=1" run_case company '' owner
has company 'RESULT owner=alta group=alta-system-os company=1' && ok "ALTA_OWNER=alta + company: group alta-system-os" \
  || { bad "company preset"; show company; }
CASE_ENV="ALTA_OWNER=zoe ALTA_GROUP=zoe-sys" run_case preset '' owner
has preset 'RESULT owner=zoe group=zoe-sys' && ok "ALTA_OWNER/ALTA_GROUP kept as given" || { bad "preset"; show preset; }

# --- plan asks once, apply reuses the answers ---
run_case asked 'bob\n\n\n' owner boot verify
boot asked '^plan args= token=unset' && ok "plan runs without --slug (alta-bootstrap asks), never with the token" \
  || { bad "plan asks"; show asked; }
boot asked '^apply args=--yes --slug bob --group bob-os token=set' \
  && ok "apply gets the plan's answers as --slug/--group (no second question); token only in apply's env" \
  || { bad "apply reuses plan answers"; show asked; }
[ "$(grep -c 'Owner slug' "$TMP/asked.out")" = 1 ] && ok "owner slug asked exactly once" || { bad "slug asked != once"; show asked; }
boot asked '^check args= token=unset' && ok "check runs after apply, without the token" || { bad "check"; show asked; }
has asked 'alta-bootstrap check: 0 DIFF, 0 FAIL' && has asked 'Done in' && ok "verification all ok -> Done" \
  || { bad "verification ok"; show asked; }
has asked '\[[0-9][0-9]\] Your setup: who you are.*([0-9]m[0-9][0-9]s)' && ok "numbered step banner with elapsed time" || { bad "step banner"; show asked; }
has asked 'FAKE_TG_TOKEN' && bad "token printed" || ok "token never printed"

# --- client pilot: preserve the reviewed module selection even when plan fills the owner arguments ---
pin=1111111111111111111111111111111111111111
CASE_ENV="ALTA_ENGINE_SHA=$pin ALTA_WITH=briefing,ipad" run_case pilot 'bob\n\n\n' owner boot verify
boot pilot '^plan args=--with briefing,ipad token=unset' &&
  boot pilot '^apply args=--yes --slug bob --group bob-os --with briefing,ipad token=set' &&
  boot pilot '^check args=--with briefing,ipad token=unset' &&
  has pilot 'Done in' && ok "pinned module selection preserved across plan, apply and check" \
  || { bad "pilot module handoff"; show pilot; }

CASE_ENV="ALTA_ENGINE_SHA=$pin ALTA_WITH=unknown-module ALTA_OWNER=bob ALTA_GROUP=bob-os FAKE_PLAN_RC=64" \
  run_case pilot_plan_fails '' owner boot verify
boot pilot_plan_fails '^plan ' && ! boot pilot_plan_fails '^apply ' &&
  has pilot_plan_fails 'no apply attempted' && ok "pinned plan failure does not apply" \
  || { bad "pilot plan failure guard"; show pilot_plan_fails; }

CASE_ENV="ALTA_ENGINE_SHA=$pin ALTA_OWNER=bob ALTA_GROUP=bob-os FAKE_CHECK_RC=1" run_case pilot_check_fails '\n' owner boot verify
boot pilot_check_fails '^check ' && ! has pilot_check_fails 'Done in' &&
  has pilot_check_fails 'pinned alta-bootstrap check' && ok "pinned check cannot pass on a summary with nonzero exit" \
  || { bad "pilot check exit guard"; show pilot_check_fails; }

CASE_ENV="ALTA_ENGINE_SHA=$pin FAKE_ENGINE_DIRTY=1" run_case pilot_dirty '' owner boot verify
! boot pilot_dirty 'args=' && has pilot_dirty 'Pinned Engine changed since checkout' &&
  ok "revalidate Engine before running any bootstrap code" || { bad "pilot Engine revalidation"; show pilot_dirty; }

run_case reserved 'alta\nalta-system-os\n\n' owner boot
boot reserved '^apply args=--yes --slug alta --group alta-system-os token=set company=1' \
  && ok "reserved slug confirmed in plan: apply gets ALTA_BOOTSTRAP_COMPANY=1 (not asked again)" || { bad "reserved"; show reserved; }

CASE_ENV="ALTA_OWNER=alta ALTA_BOOTSTRAP_COMPANY=1" run_case helios '\n' owner boot verify
boot helios '^plan args=--slug alta --group alta-system-os token=unset company=1 tg=-1001234567' \
  && boot helios '^apply args=--yes --slug alta --group alta-system-os token=set company=1' \
  && ! has helios 'Owner slug' && ok "Helios command: no owner question, plan and apply get alta / alta-system-os" \
  || { bad "helios"; show helios; }

CASE_ENV="FAKE_O1=fail" run_case o1fail 'bob\n\n\n' owner boot
boot o1fail '^apply args=--yes token=set' && ok "no O1 line in plan: apply runs without guessed values" || { bad "o1 fail"; show o1fail; }

CASE_ENV="ALTA_OWNER=bob FAKE_APPLY_RC=3" run_case applyfail '\n\n' owner boot verify
has applyfail 'apply stopped (exit 3)' && has applyfail 'check(s) to fix' && ok "apply failure: warning, FAIL line, re-run hint" \
  || { bad "apply failure"; show applyfail; }
boot applyfail '^check' && bad "check ran after a failed apply" || ok "no check after a failed apply"

CASE_ENV="ALTA_OWNER=bob ALTA_GROUP=bob-os" run_case decline 'n\n' owner boot verify
! boot decline '^apply' && has decline 'Not applied' && ok "answer n: not applied" || { bad "decline"; show decline; }
CASE_ENV="ALTA_OWNER=bob ALTA_GROUP=bob-os" run_case eof '' owner boot
! boot eof '^apply' && ok "end of input at the apply prompt: not applied" || { bad "eof"; show eof; }

# --- 1Password: optional; asked here only without the Alta window, installed only on a yes
CASE_GUI=0 CASE_ENV="ALTA_OWNER=bob ALTA_GROUP=bob-os" run_case onepass 'y\n\n' owner boot
boot onepass '^cask 1password$' && boot onepass '^cask 1password-cli$' && boot onepass '^apply ' && has onepass 'Do you use 1Password' \
  && ok "1Password: asked in Terminal mode, both casks on a yes, then apply" || { bad "1password yes"; show onepass; }
CASE_GUI=0 CASE_ENV="ALTA_OWNER=bob ALTA_GROUP=bob-os" run_case onepass_no '\n\n' owner boot
! boot onepass_no '^cask' && boot onepass_no '^apply ' && ok "1Password: the default (Enter) installs nothing" || { bad "1password no"; show onepass_no; }

# --- the setup answered in the Alta window: no Terminal question, an answers file (slug from YOUR name), no Y/n
mkdir -p "$TMP/home-appsetup/.config/alta"
printf '%s' '{"daemon_name":"Altaïs","owner_name":"Cédric Dupont","language":"French","timezone":"Europe/Paris","embeddings":"local","onepassword":"yes","setup":"done"}' \
  > "$TMP/home-appsetup/.config/alta/onboarding.json"
CASE_GUI=0 CASE_ENV="FAKE_WELCOME=1 ALTA_SETUP_POLL=1" run_case appsetup '' owner boot
boot appsetup '^plan args=--non-interactive --answers ' && boot appsetup '^apply args=--yes --slug cedric --group cedric-os --answers ' \
  && boot appsetup '^cask 1password$' && ! has appsetup 'Owner slug' && ! has appsetup 'Set up your system now' && ! has appsetup 'Do you use 1Password' \
  && has appsetup 'Cédric Dupont, French, Europe/Paris, memory local' \
  && ok "setup from the Alta window: answers file, slug cedric from the owner's name (not the Daemon's), 1Password, no prompts" \
  || { bad "app setup"; show appsetup; }
grep -q '"slug": "cedric"' "$TMP/home-appsetup/answers.json" && grep -q '"embeddings": "ollama"' "$TMP/home-appsetup/answers.json" \
  && grep -q '"hosting": "later"' "$TMP/home-appsetup/answers.json" && grep -q '"display_name": "Cédric Dupont"' "$TMP/home-appsetup/answers.json" \
  && ok "answers file: slug, display name, embeddings ollama, hosting later" || { bad "answers file"; cat "$TMP/home-appsetup/answers.json"; }
[ -n "$(ls /tmp/alta-setup.* 2>/dev/null)" ] && bad "setup answers file left behind" || ok "setup answers file removed after apply"
# the window is open but nothing answered yet: Enter answers in the Terminal instead
CASE_GUI=0 CASE_ENV="FAKE_WELCOME=1 ALTA_SETUP_POLL=1 ALTA_OWNER=bob ALTA_GROUP=bob-os" CASE_HOLD=2 run_case appwait '\n\n\n' owner boot
has appwait 'Answer there, or press Enter' && has appwait 'Do you use 1Password' && boot appwait '^apply args=--yes --slug bob' \
  && ok "window open, setup not answered: Enter falls back to the Terminal questions" || { bad "app wait"; show appwait; }

run_case die '' diepart
has die 'FAIL.*boom' && has die 'run the same command again' && ok "die(): FAIL line + re-run hint + log path" || { bad "die"; show die; }

# --- progress bar in Alta.app: STEP_TOTAL equals the step() calls
n_steps="$(grep -cE '(^|[;)] *| )step "' "$SRC")"; t_steps="$(sed -n 's/.*STEP_TOTAL=\([0-9]*\).*/\1/p' "$SRC" | head -1)"
[ "$n_steps" = "$t_steps" ] && ok "progress: STEP_TOTAL=$t_steps matches the step() calls" || bad "STEP_TOTAL=$t_steps but $n_steps step() calls"

# --- rc18: password once (Homebrew must not reset the sudo timestamp), keepalive safe under curl | bash ---
pre="$(slice '# ---------- 0. Preflight' '# ---------- 0b.')"
printf '%s\n' "$pre" | grep -q '^export HOMEBREW_SUDO_CHECKED=1$' \
  && [ "$(printf '%s\n' "$pre" | grep -n 'sudo -v' | head -n1 | cut -d: -f1)" -lt "$(printf '%s\n' "$pre" | grep -n '^export HOMEBREW_SUDO_CHECKED=1$' | cut -d: -f1)" ] \
  && ok "sudo: HOMEBREW_SUDO_CHECKED=1 exported after sudo -v, before any brew (no second password at the Tailscale .pkg)" \
  || bad "sudo: HOMEBREW_SUDO_CHECKED=1 missing or before sudo -v"
printf '%s\n' "$pre" | grep -q 'while kill -0 "\$\$" 2>/dev/null; do sudo -n true; sleep 50; done ) </dev/null >/dev/null 2>&1 &' \
  && grep -q '^trap install_cleanup EXIT$' "$SRC" \
  && grep '^install_cleanup()' "$SRC" | grep -q 'welcome_stop;.*kill "$SUDO_KEEPALIVE"' \
  && ok "sudo keepalive: never prompts (-n), detached from the script's stdin and the log, killed on exit" \
  || bad "sudo keepalive line changed"

# --- rc18: Claude Code signed in and past its first run BEFORE the OpenClaw model provider ---
l_claude="$(grep -n '^  step "Claude Code sign-in' "$SRC" | cut -d: -f1)"; l_prov="$(grep -n 'step "OpenClaw model provider' "$SRC" | cut -d: -f1)"
[ -n "$l_claude" ] && [ -n "$l_prov" ] && [ "$l_claude" -lt "$l_prov" ] \
  && ok "order: Claude Code sign-in (line $l_claude) comes before the OpenClaw model provider (line $l_prov)" || bad "order Claude/OpenClaw"
{ echo 'prefetch_openclaw() { :; }'; slice '# ---------- 7.' '# ---------- 8.'; } > "$TMP/claude.sh"   # the OpenClaw prefetch is section 6's
mkdir -p "$TMP/rbin"; ln -sf /usr/bin/jq "$TMP/rbin/jq"
printf '#!/bin/sh\nexit 44\n' > "$TMP/rbin/security"; chmod +x "$TMP/rbin/security"   # never this Mac's Keychain
# fake claude: state in $HOME (.fake-signed-in, ~/.claude.json). The "second Terminal window" is simulated by
# `auth status` itself: after FAKE_SIGNIN_AFTER status calls it signs in and finishes the first run; after
# FAKE_ONBOARD_AFTER calls it only finishes the first run. -p answers OK only when signed in and onboarded
# (FAKE_CLAUDE_MUTE: never answers). An interactive launch (no argument) is logged: install.sh must never do it.
cat > "$TMP/fake-claude" <<'EOF'
#!/bin/bash
echo "claude $*" >> "$HOME/claude.calls"
case "$1" in
  --version) echo "2.1.330 (Claude Code)"; exit 0 ;;
  auth) case "$2" in
          status) n=$(( $(cat "$HOME/status.n" 2>/dev/null || echo 0) + 1 )); echo "$n" > "$HOME/status.n"
                  if [ -n "${FAKE_SIGNIN_AFTER:-}" ] && [ "$n" -ge "$FAKE_SIGNIN_AFTER" ]; then
                    [ "$(cat "$HOME/.fake-signed-in" 2>/dev/null)" = new ] || echo new > "$HOME/.fake-signed-in"
                    echo '{"hasCompletedOnboarding": true, "oauthAccount": {}}' > "$HOME/.claude.json"; fi
                  if [ -n "${FAKE_ONBOARD_AFTER:-}" ] && [ "$n" -ge "$FAKE_ONBOARD_AFTER" ]; then
                    echo '{"hasCompletedOnboarding": true}' > "$HOME/.claude.json"; fi
                  [ -f "$HOME/.fake-signed-in" ] && echo "{\"loggedIn\": true, \"as\": \"$(cat "$HOME/.fake-signed-in")\"}" \
                    || echo '{"loggedIn": false}'; exit 0 ;;
          login) touch "$HOME/.fake-signed-in"; exit 0 ;;
        esac ;;
  -p) [ -z "${FAKE_CLAUDE_MUTE:-}" ] && [ -f "$HOME/.fake-signed-in" ] && grep -q '"hasCompletedOnboarding": true' "$HOME/.claude.json" 2>/dev/null \
        && { echo OK; exit 0; }; echo "Invalid API key · Please run /login" >&2; exit 1 ;;
  "") echo "INTERACTIVE pwd=$PWD"; exit 0 ;;
esac
exit 0
EOF
chmod +x "$TMP/fake-claude"
claude_home() { mkdir -p "$TMP/home-$1/.local/bin"; cp "$TMP/fake-claude" "$TMP/home-$1/.local/bin/claude"; }
calls() { cat "$TMP/home-$1/claude.calls" 2>/dev/null; }
never_opened() { ! calls "$1" | grep -q '^claude $' && ! calls "$1" | grep -q 'auth login'; }
RPATH="PATH=$TMP/rbin:$TMP/bin:/usr/bin:/bin"
FAST="ALTA_CLAUDE_POLL=1 ALTA_OPEN_CMD=/usr/bin/false"   # never open a real Terminal window from a test

claude_home cfresh
CASE_HOLD=8 CASE_ENV="$RPATH $FAST FAKE_SIGNIN_AFTER=3" run_case cfresh '' claude
has cfresh 'open a SECOND Terminal window' && has cfresh 'cd ~/alta_system && claude' && has cfresh 'signed in, and it answers' \
  && never_opened cfresh && calls cfresh | grep -q '^claude -p --no-session-persistence' \
  && ok "Claude fresh (card 6ab98a8a): never opens Claude Code itself, tells to run it in a second window, continues on its own once it answers" \
  || { bad "Claude fresh"; show cfresh; calls cfresh; }

claude_home copen
CASE_HOLD=8 CASE_ENV="$RPATH ALTA_CLAUDE_POLL=1 ALTA_OPEN_CMD=/usr/bin/true FAKE_SIGNIN_AFTER=3" run_case copen '' claude
has copen 'SECOND Terminal window just opened' && [ -x "$TMP/home-copen/.config/alta/claude-signin.command" ] && grep -q 'type /exit' "$TMP/home-copen/.config/alta/claude-signin.command" && bash -n "$TMP/home-copen/.config/alta/claude-signin.command" && never_opened copen \
  && ok "Claude fresh, Terminal opens: the installer opens Claude Code in a second window itself (a .command file), then continues" \
  || { bad "Claude opens Terminal"; show copen; }

claude_home cdone; touch "$TMP/home-cdone/.fake-signed-in"; echo '{"hasCompletedOnboarding": true}' > "$TMP/home-cdone/.claude.json"
CASE_ENV="$RPATH" run_case cdone '' claude
has cdone 'signed in, and it answers' && ! has cdone 'SECOND Terminal' && never_opened cdone \
  && ok "Claude already signed in and onboarded (the rerun): no wait, no launch, just the answer check" || { bad "Claude done"; show cdone; calls cdone; }

claude_home csigned; touch "$TMP/home-csigned/.fake-signed-in"; echo '{"oauthAccount": {}}' > "$TMP/home-csigned/.claude.json"
CASE_HOLD=8 CASE_ENV="$RPATH $FAST FAKE_ONBOARD_AFTER=5" run_case csigned '' claude
has csigned 'signed in, and it answers' && [ "$(grep -c "waiting for Claude Code's first run" "$TMP/csigned.out")" = 1 ] && never_opened csigned \
  && ok "Claude signed in but first run not done (the M4 Pro case): waits for /exit in the other window, says so once" \
  || { bad "Claude signed, no first run"; show csigned; calls csigned; }

# an older sign-in kept in the Keychain, no account on record (a reinstall after uninstall.sh, cedric-mac-mini): the
# first run finishing (FAKE_ONBOARD_AFTER) is not enough, only the sign-in made in the window (FAKE_SIGNIN_AFTER) is
claude_home cstale; echo old > "$TMP/home-cstale/.fake-signed-in"
CASE_HOLD=12 CASE_ENV="$RPATH $FAST FAKE_ONBOARD_AFTER=3 FAKE_SIGNIN_AFTER=7" run_case cstale '' claude
p1="$(grep -n '^claude -p' "$TMP/home-cstale/claude.calls" | head -1 | cut -d: -f1)"
s7="$(grep -n '^claude auth status' "$TMP/home-cstale/claude.calls" | sed -n 7p | cut -d: -f1)"
has cstale 'signed in, and it answers' && [ -n "$p1" ] && [ -n "$s7" ] && [ "$p1" -gt "$s7" ] && never_opened cstale \
  && ok "Claude: an older sign-in left in the Keychain does not count; only the owner's sign-in in the window does" \
  || { bad "Claude stale sign-in"; show cstale; calls cstale; }

claude_home cmute
CASE_ENV="$RPATH $FAST FAKE_CLAUDE_MUTE=1" run_case cmute 'skip\n' claude
has cmute "Claude Code not signed in: run 'claude' once" && never_opened cmute \
  && ok "Claude never answers: skip continues with a warning" || { bad "Claude mute"; show cmute; calls cmute; }

claude_home cwait
CASE_HOLD=8 CASE_ENV="$RPATH $FAST ALTA_CLAUDE_WAIT=3" run_case cwait '' claude
has cwait 'still not answering after' && never_opened cwait \
  && ok "Claude wait is bounded (ALTA_CLAUDE_WAIT): warning, the install continues" || { bad "Claude wait bound"; show cwait; calls cwait; }

claude_home ceof
CASE_ENV="$RPATH $FAST ALTA_CLAUDE_WAIT=3" run_case ceof '' claude
{ has ceof 'input closed' || has ceof 'still not answering after'; } && never_opened ceof \
  && ok "Claude wait: end of input never hangs (stops with the re-run hint, or at the wait bound)" || { bad "Claude eof"; show ceof; }

# --- card 3be798e3: the OpenClaw smoke turn runs with no tools, in an empty temp dir, bounded, JSON via a file ---
oa="$(slice 'OC_LIVE=0' 'if [ "${SKIP_OPENCLAW_SETUP')"
printf '%s\n' "$oa" | grep -q -- "--cwd \"\$d\"" && printf '%s\n' "$oa" | grep -q -- "--config-override '{\"tools\":{\"deny\":\[\"\*\"\]}}'" \
  && printf '%s\n' "$oa" | grep -q 'alarm shift' && ! printf '%s\n' "$oa" | grep -q 'cd "\$HOME"' \
  && ok "oc_answers: --cwd temp dir, every tool denied, 300 s bound, not in \$HOME" || bad "oc_answers shape"
cat > "$TMP/rbin/openclaw" <<'EOF'
#!/bin/bash
echo "openclaw $* cwd=$PWD" >> "$HOME/oc.calls"
if [ "${FAKE_OC_BUSY:-0}" -gt 0 ] && [ "$(grep -c 'agent exec' "$HOME/oc.calls")" -le "$FAKE_OC_BUSY" ]; then
  echo '{"ok":false,"final":"","error":{"message":"state is undergoing offline maintenance by sqlite-maintenance process 1; retry when it finishes"}}'; exit 0; fi
[ "${FAKE_OC_FINAL:-}" ] && printf '{"final":"%s","ok":true}\n' "$FAKE_OC_FINAL"; exit 0
EOF
chmod +x "$TMP/rbin/openclaw"
{ echo "$oa"; echo 'oc_answers && echo ANSWERS || echo SILENT; oc_answers && echo CACHED; ls -d "${TMPDIR:-/tmp}"/tmp.* 2>/dev/null | wc -l | tr -d " " | sed "s/^/LEFT=/"'; } > "$TMP/oapart.sh"
CASE_ENV="$RPATH FAKE_OC_FINAL=smoke-ok" run_case oaok '' oapart
has oaok 'ANSWERS' && has oaok 'CACHED' && [ "$(grep -c . "$TMP/home-oaok/oc.calls")" = 1 ] && ! grep -q "cwd=$TMP/home-oaok\$" "$TMP/home-oaok/oc.calls" \
  && ok "oc_answers: smoke-ok -> answers, cached (one call), not run from \$HOME" || { bad "oc_answers ok"; show oaok; cat "$TMP/home-oaok/oc.calls"; }
CASE_ENV="$RPATH FAKE_OC_FINAL=nope" run_case oano '' oapart
has oano 'SILENT' && ok "oc_answers: wrong answer -> not answering" || { bad "oc_answers no"; show oano; }
# clean run 2026-12-02: the Gateway just restarted, its state database is in maintenance for a few seconds
{ echo 'sleep() { :; }'; echo "$oa"; echo 'oc_answers && echo ANSWERS || echo SILENT'; } > "$TMP/oabusypart.sh"
CASE_ENV="$RPATH FAKE_OC_FINAL=smoke-ok FAKE_OC_BUSY=2" run_case oabusy '' oabusypart
has oabusy 'ANSWERS' && [ "$(grep -c . "$TMP/home-oabusy/oc.calls")" = 3 ] \
  && ok "oc_answers: Gateway state in maintenance -> waits and retries, then answers (no setup reopened)" || { bad "oc_answers busy"; show oabusy; }

# --- rehearsal 2026-11-29: claude_answers wants the word OK, not the letters (an expired-token error holds "ok") ---
{ slice 'bounded() {' 'claude_ready() {'
  echo 'CLAUDE="$FAKE_ANS"; claude_answers && echo ANSWERS || echo SILENT'; } > "$TMP/capart.sh"
for reply in "OAuth token has expired. Please run /login" "Invalid token" "OK." "ok"; do
  printf '#!/bin/bash\necho "%s"\n' "$reply" > "$TMP/bin/fake-ans"; chmod +x "$TMP/bin/fake-ans"
  got="$(HOME="$TMP" FAKE_ANS="$TMP/bin/fake-ans" bash -c ". '$TMP/capart.sh'" 2>&1)"
  case "$reply" in OK.|ok) want=ANSWERS ;; *) want=SILENT ;; esac
  [ "$got" = "$want" ] && ok "claude_answers: '$reply' -> $want" || bad "claude_answers: '$reply' gave '$got', wanted $want"
done

# --- card 06b6a2a6: unsearchable PATH directories detected; /usr/local(/bin) repaired with sudo chmod 755 ---
{ slice 'path_dirs_unsearchable() {' 'step "PATH directories"'; echo 'path_dirs_unsearchable | sed "s/^/BAD=/"'; } > "$TMP/pdpart.sh"
mkdir -p "$TMP/locked"; chmod 000 "$TMP/locked"
CASE_ENV="PATH=$TMP/locked:$TMP/bin:/usr/bin:/bin" run_case pd '' pdpart
chmod 755 "$TMP/locked"
has pd "BAD=$TMP/locked" && ! has pd "BAD=$TMP/bin" && ok "PATH check: a 000 directory in PATH is reported, a normal one is not" || { bad "PATH check"; show pd; }
grep -q 'sudo chmod 755 "\$d"' <<<"$(slice '# ---------- 5b.' '# ---------- 6.')" \
  && grep -q 'vline "PATH directories searchable"' "$SRC" \
  && ok "PATH check: /usr/local(/bin) repaired with sudo chmod 755 after the Apps step, and re-checked in Verification" || bad "PATH repair wiring"

# --- rc18: OpenClaw app, each failing stage named (download, checksum, mount), sha256 checked ---
{ slice '# ---------- OpenClaw app + CLI download' '# ---------- 6b.'; slice '# ---------- 8.' '# ---------- 9.'; } \
  | sed "s#/Applications#$TMP/Apps#g" > "$TMP/ocapp.sh"
printf 'fake dmg bytes\n' > "$TMP/dmg-bytes"
DMG_SUM="$(shasum -a 256 "$TMP/dmg-bytes" | cut -d' ' -f1)"
cat > "$TMP/rbin/curl" <<EOF
#!/bin/bash
for a in "\$@"; do case "\$a" in https://api.github.com/*) api=1 ;; esac; done
if [ -n "\${api:-}" ]; then
  printf '[{"draft":false,"prerelease":false,"assets":[{"name":"OpenClaw-2026.11.10-arm64.zip","browser_download_url":"https://x/zip","digest":"sha256:00"},{"name":"OpenClaw-2026.11.10-arm64.dmg","browser_download_url":"https://x/OpenClaw-2026.11.10-arm64.dmg","digest":"sha256:%s"}]}]' "\${FAKE_SUM:-$DMG_SUM}"; exit 0
fi
[ -n "\${FAKE_DL_FAIL:-}" ] && exit 22
while [ \$# -gt 0 ]; do [ "\$1" = -o ] && cp "$TMP/dmg-bytes" "\$2"; shift; done; exit 0
EOF
cat > "$TMP/rbin/hdiutil" <<'EOF'
#!/bin/bash
echo "hdiutil $*" >> "$HOME/hdiutil.calls"
if [ "$1" = attach ]; then
  [ -n "${FAKE_MOUNT_FAIL:-}" ] && { echo "hdiutil: attach failed - no mountable file systems" >&2; exit 1; }
  while [ $# -gt 0 ]; do [ "$1" = -mountpoint ] && mkdir -p "$2/OpenClaw.app"; shift; done; exit 0
fi
exit 0
EOF
printf '#!/bin/bash\nexit 0\n' > "$TMP/rbin/codesign"; printf '#!/bin/bash\nexit 0\n' > "$TMP/rbin/spctl"
chmod +x "$TMP/rbin/"*
mkdir -p "$TMP/Apps"
CASE_ENV="$RPATH" run_case appok '' ocapp
has appok 'downloading OpenClaw-2026.11.10-arm64.dmg' && has appok 'OpenClaw.app installed (signed, notarized)' \
  && [ -d "$TMP/Apps/OpenClaw.app" ] && grep -q 'attach -nobrowse -readonly -noautoopen' "$TMP/home-appok/hdiutil.calls" \
  && ok "OpenClaw app: arm64 DMG picked (not the zip), sha256 matches GitHub's digest, mounted, copied" || { bad "app ok"; show appok; }
rm -rf "$TMP/Apps/OpenClaw.app"
CASE_ENV="$RPATH FAKE_DL_FAIL=1" run_case appdl '' ocapp
has appdl 'download of OpenClaw-2026.11.10-arm64.dmg failed (curl exit 22)' && [ ! -e "$TMP/home-appdl/hdiutil.calls" ] \
  && ok "OpenClaw app: a failed download says so (curl exit code), no mount" || { bad "app download"; show appdl; }
CASE_ENV="$RPATH FAKE_SUM=deadbeef" run_case appsum '' ocapp
has appsum "does not match GitHub's sha256" && [ ! -e "$TMP/home-appsum/hdiutil.calls" ] && [ ! -d "$TMP/Apps/OpenClaw.app" ] \
  && ok "OpenClaw app: sha256 mismatch -> not mounted, not installed" || { bad "app sum"; show appsum; }
CASE_ENV="$RPATH FAKE_MOUNT_FAIL=1" run_case appmnt '' ocapp
has appmnt 'hdiutil could not mount OpenClaw-2026.11.10-arm64.dmg: hdiutil: attach failed - no mountable file systems' \
  && [ ! -d "$TMP/Apps/OpenClaw.app" ] && ok "OpenClaw app: a failed mount says so with hdiutil's own message" || { bad "app mount"; show appmnt; }

bash -n "$SRC" && ok "install.sh parses" || bad "install.sh does not parse"
# --- model choice (6b): ALTA_MODEL wins, then the saved answer; no terminal and no answer means local; never Claude Code unless chosen ---
{ cat "$TMP/prelude.sh"
  echo 'TTY_OK=0; WELCOME_STARTED=0; answers_python() { return 1; }; answers_get() { printf %s "${FAKE_SAVED:-}"; }; brew() { :; }; ollama() { :; }'
  slice '# ---------- 6b.' '# ---------- 7.'
  echo 'echo "MODEL=$ALTA_MODEL LOCAL=$LOCAL_MODEL"'; } > "$TMP/model.sh"
mkdir -p "$TMP/home-model/Library/Logs"
mrun() { env HOME="$TMP/home-model" "$@" bash "$TMP/model.sh" </dev/null 2>&1; }
mrun ALTA_MODEL=codex | grep -q '^MODEL=codex LOCAL=$' && ok "model: ALTA_MODEL=codex, no local download" || bad "model env"
mrun FAKE_SAVED=claude | grep -q '^MODEL=claude' && ok "model: the journey's answer is used" || bad "model answer"
out="$(mrun ALTA_MODEL=bogus ALTA_LOCAL_MODEL=qwen3:4b)"
grep -q '^MODEL=local LOCAL=qwen3:4b$' <<<"$out" && grep -q 'no model chosen' <<<"$out" && ok "model: nothing valid and no terminal means local, said so" || { bad "model default"; echo "$out"; }
grep -q 'if \[ "${ALTA_MODEL:-claude}" = claude \]; then' "$SRC" && ok "Claude Code is installed only when Claude is the model" || bad "claude gate"

echo "flow: $pass passed, $fail failed"
[ "$fail" = 0 ]
