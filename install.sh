#!/bin/bash
# install.sh (Alta System OS): first-boot setup of a fresh Mac as an Alta System host.
#
# Usage (as the admin user, NOT with sudo):   curl -fsSL https://os.altasystem.ai/install | bash
# Re-runnable: every step checks before acting. Log: ~/Library/Logs/alta-system-install-<timestamp>.log
# After the machine steps it fetches Alta System OS (public, no account needed) at the pinned release
# into ~/alta_system/alta-system/engine and runs `engine/scripts/install/alta-bootstrap plan`, then asks before
# `apply`. alta-bootstrap asks your owner name and group and installs your system; this script creates nothing hosted.
# Claude Code is installed and must be signed in before anything uses it: the script waits while you run `claude` in a
# second Terminal window (it never opens Claude Code itself), or detects an earlier sign-in.
# Before bootstrap it sets up OpenClaw on the terminal: CLI, your model provider (you choose and sign in), the Gateway
# service, a live inference check, then Telegram: your bot token (hidden prompt, @BotFather) and a group with topics,
# or "skip". alta-bootstrap then creates one topic per core agent in that group.
#
# Optional env overrides:
#   ALTA_COMPUTER_NAME="My Mac"   ALTA_HOST_NAME="my-mac"   (machine is renamed only if ALTA_COMPUTER_NAME is set)
#   SKIP_OPENCLAW_APP=1   SKIP_GUI_APPS=1   SKIP_BOOTSTRAP=1 (stop after the machine steps)
#   SKIP_OPENCLAW_SETUP=1 (no OpenClaw CLI/provider/Gateway/Telegram steps)
#   ALTA_OWNER=marie    ALTA_GROUP=marie-os    (owner slug and GitLab group: alta-bootstrap then does not ask them)
#   ALTA_BOOTSTRAP_COMPANY=1 (Alta System's own install: allows the reserved slug alta, group alta-system-os)
#   ALTA_ANSWERS=<base64url JSON> (same as --answers: onboarding answers from the website journey, see below)
#   ALTA_ENGINE_SHA=<approved full commit, default: the current release>  ALTA_WITH=<optional comma-separated workflow ids of alta-system/workflows> (pinned install)
#
# What it does NOT do (needs a human, listed at the end): sign-ins other than Claude Code and the OpenClaw model
# provider (GitHub, Tailscale, 1Password), FileVault. The Claude Code and OpenClaw sign-ins are interactive, on
# your terminal. The Claude desktop app is not part of the install (Claude Code, the CLI, is).
# The Mac password is asked once: sudo stays valid for the whole run (background `sudo -n true` every 50 s, killed on
# exit) and Homebrew is told sudo was checked, so its first sudo does not reset the timestamp (Tailscale's .pkg).
# The password itself is never stored.
# It never writes or prints secrets: the sign-ins talk to the terminal directly, never to the log; the Telegram bot
# token is read hidden, held in memory, handed to OpenClaw's secret store on stdin and to alta-bootstrap in its env.
# gbrain's Postgres (Homebrew postgresql@N + pgvector, N = the major pgvector builds for, @18 today; loopback only) is
# installed by alta-bootstrap S3, not here.
# Supabase (and the Docker Desktop it needs) is an opt-in add-on: alta-bootstrap apply --with supabase.

# Piped install (curl ... | bash): bash reads this script from stdin as it runs, so any command that reads stdin would
# swallow the rest of the script. The whole body is one { ... } group: bash parses it completely before running any
# of it, and every command below gets the terminal or an explicit redirect, never the unread script.
{
set -u
set -o pipefail

# ---------- Arguments: onboarding answers from the website journey ----------
# curl -fsSL https://os.altasystem.ai/install | bash -s -- --answers <base64url JSON>   (or env ALTA_ANSWERS)
ANSWERS_B64="${ALTA_ANSWERS:-}"
while [ $# -gt 0 ]; do
  case "$1" in
    --answers) [ $# -ge 2 ] && [ -n "$2" ] || { echo "install.sh: --answers needs a value (copy the whole command again)" >&2; exit 2; }
      ANSWERS_B64="$2"; shift 2 ;;
    --answers=*) ANSWERS_B64="${1#--answers=}"; shift ;;
    *) echo "install.sh: unknown argument $1 (only --answers is accepted)" >&2; exit 2 ;;
  esac
done

COMPUTER_NAME="${ALTA_COMPUTER_NAME:-}"
HOST_NAME="${ALTA_HOST_NAME:-$(printf '%s' "$COMPUTER_NAME" | tr '[:upper:] ' '[:lower:]-' | tr -cd 'a-z0-9-')}"

# ---------- Packages (source: knowledge_base/06-deployment/modules) ----------
# dev-tooling: gh (Alta System OS and open-source deps live on GitHub; glab comes later with GitLab hosting) uv gitleaks | openclaw-core: node sqlite (M4) | os-core-repo: python@3.13 (tomllib)
# gbrain-local: ollama | backup: restic | voice/media: ffmpeg whisper.cpp | helpers: git jq ripgrep coreutils
FORMULAE="git gh uv gitleaks node python@3.13 sqlite jq ripgrep coreutils ollama restic ffmpeg whisper.cpp"
# tailscale | password-manager-1password | chrome-real-browser (OpenClaw real browser) | obsidian
CASKS_GUI="tailscale-app 1password 1password-cli google-chrome obsidian"

# ---------- Banner (animated on a terminal; static when piped, NO_COLOR or ALTA_NO_ANIM=1) ----------
ALTA_ART=(
  ' █████╗ ██╗     ████████╗ █████╗'
  '██╔══██╗██║     ╚══██╔══╝██╔══██╗'
  '███████║██║        ██║   ███████║'
  '██╔══██║██║        ██║   ██╔══██║'
  '██║  ██║███████╗   ██║   ██║  ██║'
  '╚═╝  ╚═╝╚══════╝   ╚═╝   ╚═╝  ╚═╝'
  ''
  '███████╗██╗   ██╗███████╗████████╗███████╗███╗   ███╗'
  '██╔════╝╚██╗ ██╔╝██╔════╝╚══██╔══╝██╔════╝████╗ ████║'
  '███████╗ ╚████╔╝ ███████╗   ██║   █████╗  ██╔████╔██║'
  '╚════██║  ╚██╔╝  ╚════██║   ██║   ██╔══╝  ██║╚██╔╝██║'
  '███████║   ██║   ███████║   ██║   ███████╗██║ ╚═╝ ██║'
  '╚══════╝   ╚═╝   ╚══════╝   ╚═╝   ╚══════╝╚═╝     ╚═╝'
)
ALTA_W=53
ALTA_TAGLINE="Machine setup, step 0"

# Blocks in the terminal's own ink (bold), their shadow dimmed: works on light and dark profiles.
alta_shade() {
  local s="$1" d=$'\033[2m' n=$'\033[22;1m' ch
  for ch in '╗' '╔' '═' '║' '╝' '╚'; do s="${s//$ch/$d$ch$n}"; done
  printf '%s' "$s"
}

# n copies of a string (concatenation only: safe in any locale)
alta_rep() { local n="$1" out=""; while [ "$n" -gt 0 ]; do out="$out$2"; n=$((n - 1)); done; printf '%s' "$out"; }

# The Point (a square) travels along a hairline, then rests at the end.
alta_trait() {
  local animate="$1" label="$2" i
  if [ "$animate" = 1 ]; then
    for ((i = 0; i < ALTA_W; i += 3)); do
      printf '\r  \033[2m%s\033[22m■\033[2m%s\033[0m' "$(alta_rep "$i" ─)" "$(alta_rep $((ALTA_W - 1 - i)) ─)"
      sleep 0.012
    done
    printf '\r  \033[2m%s\033[0m■\n  ' "$(alta_rep $((ALTA_W - 1)) ─)"
    for ((i = 0; i < ${#label}; i++)); do printf '%s' "${label:i:1}"; sleep 0.018; done   # label is ASCII
    printf '\n\n'
  else
    printf '  %s■\n  %s\n\n' "$(alta_rep $((ALTA_W - 1)) ─)" "$label"
  fi
}

alta_banner() {
  local rows=${#ALTA_ART[@]} col r k b animate=0
  if [ -t 1 ] && [ "${TERM:-dumb}" != dumb ] && [ -z "${NO_COLOR:-}" ] && [ "${ALTA_NO_ANIM:-0}" != 1 ]; then
    animate=1
  fi
  printf '\n'
  if [ "$animate" = 1 ]; then
    # Byte offsets, not characters: box-drawing glyphs are 3 bytes in UTF-8, the space is 1.
    # Runs in a subshell with LC_ALL=C so substrings are byte-based whatever the user's locale.
    (
      export LC_ALL=C
      local pos=()
      for ((r = 0; r < rows; r++)); do pos[r]=0; done
      printf '\033[?25l'; trap 'printf "\033[?25h\033[0m\n"; exit 130' INT
      for ((r = 0; r < rows; r++)); do printf '\n'; done
      # Sweep: reveal the wordmark two columns at a time, like a hand crossing a dial.
      for ((col = 0; col < ALTA_W; col += 2)); do
        printf '\033[%dA' "$rows"
        for ((r = 0; r < rows; r++)); do
          for k in 1 2; do
            b=${pos[r]}
            if [ "$b" -lt "${#ALTA_ART[r]}" ]; then
              if [ "${ALTA_ART[r]:b:1}" = " " ]; then pos[r]=$((b + 1)); else pos[r]=$((b + 3)); fi
            fi
          done
          printf '\r\033[K  \033[1m%s\033[0m\n' "$(alta_shade "${ALTA_ART[r]:0:${pos[r]}}")"
        done
        sleep 0.014
      done
      printf '\n'; alta_trait 1 "$ALTA_TAGLINE"
      printf '\033[?25h'
    ) || exit 130
  else
    for ((r = 0; r < rows; r++)); do printf '  %s\n' "${ALTA_ART[r]}"; done
    printf '\n'; alta_trait 0 "$ALTA_TAGLINE"
  fi
}
alta_banner

# ---------- Helpers ----------
TS="$(date +%Y%m%d-%H%M%S)"
LOG="$HOME/Library/Logs/alta-system-install-$TS.log"
mkdir -p "$HOME/Library/Logs"
exec > >(tee -a "$LOG") 2>&1

c_blue=$'\033[1;34m'; c_green=$'\033[1;32m'; c_yellow=$'\033[1;33m'; c_red=$'\033[1;31m'; c_off=$'\033[0m'
# Numbered steps with the elapsed time, so the owner always sees where the run is (and which step to name if it stops).
STEP_N=0; T0=$SECONDS
elapsed() { local s=$((SECONDS - T0)); printf '%dm%02ds' $((s / 60)) $((s % 60)); }
step() { if [ -n "${WELCOME_TMP:-}" ] && [ -d "$WELCOME_TMP" ]; then printf '%s\n' "$*" > "$WELCOME_TMP/status"; fi; STEP_N=$((STEP_N + 1)); printf '\n%s==> [%02d] %s%s  (%s)\n' "$c_blue" "$STEP_N" "$*" "$c_off" "$(elapsed)"; }
ok()   { printf '%s  ok%s %s\n' "$c_green" "$c_off" "$*"; }
warn() { printf '%s  !!%s %s\n' "$c_yellow" "$c_off" "$*"; WARNINGS="${WARNINGS}\n  - $*"; }
die()  { printf '%s  FAIL%s %s\n' "$c_red" "$c_off" "$*"
         printf '  Fix the cause, then run the same command again: finished steps are checked and skipped.\n  Log: %s\n' "$LOG"
         exit 1; }
WARNINGS=""
TTY_OK=0; if ( : </dev/tty ) 2>/dev/null && [ -w /dev/tty ]; then TTY_OK=1; fi

# ---------- Client pilot release ----------
# An immutable commit from Alta's Engine repository, not a branch, tag or arbitrary repository URL.
# Default: the current approved release of Alta System OS. ALTA_ENGINE_SHA
# overrides it with another approved commit; ALTA_ENGINE_SHA= (set and empty) installs the Engine's default branch
# unpinned (Alta System's own tests). SKIP_BOOTSTRAP=1 without ALTA_ENGINE_SHA stops before the Engine: no pin then.
ENGINE_SHA_RELEASE="01115dbc75701192afdb394471c98d3a8c7d4293"
ENGINE_SHA="${ALTA_ENGINE_SHA-$ENGINE_SHA_RELEASE}"
if [ "${SKIP_BOOTSTRAP:-0}" = 1 ] && [ -z "${ALTA_ENGINE_SHA+x}" ]; then ENGINE_SHA=""; fi
ALTA_REPO="${ALTA_REPO:-alta-system-os/alta}"
ENGINE_URL="https://github.com/$ALTA_REPO.git"
WORKFLOW_SELECTION="${ALTA_WITH:-}"
PILOT_ARGS=()
pilot_validate() {
  if [ -z "$ENGINE_SHA" ]; then
    [ -z "$WORKFLOW_SELECTION" ] || die "ALTA_WITH requires an approved ALTA_ENGINE_SHA."
    return 0
  fi
  [[ "$ENGINE_SHA" =~ ^[0-9a-f]{40}$ ]] || die "ALTA_ENGINE_SHA must be a full 40-character lowercase commit SHA."
  [ "${SKIP_BOOTSTRAP:-0}" != 1 ] || die "ALTA_ENGINE_SHA cannot be combined with SKIP_BOOTSTRAP=1."
  if [ -n "$WORKFLOW_SELECTION" ]; then
    local id='[a-z0-9]+(-[a-z0-9]+)*' csv
    csv="^${id}(,${id})*$"
    [[ "$WORKFLOW_SELECTION" =~ $csv ]] || die "ALTA_WITH must be a comma-separated list of workflow IDs (no spaces)."
    PILOT_ARGS=(--with "$WORKFLOW_SELECTION")
  fi
}
engine_pin_git_env() {
  # Do not let a caller's hook/worktree environment redirect Git outside the verified checkout.
  unset GIT_DIR GIT_WORK_TREE GIT_COMMON_DIR GIT_INDEX_FILE GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES
  export GIT_NO_REPLACE_OBJECTS=1
}
engine_pin_verify() (
  engine_pin_git_env
  local repo="$1" origin head status top
  [ -e "$repo/.git" ] && [ ! -L "$repo" ] || return 1
  top="$(git -C "$repo" rev-parse --show-toplevel)" || return 1
  [ "$top" = "$(cd "$repo" && pwd -P)" ] || return 1
  origin="$(git -C "$repo" config --local --get remote.origin.url)" || return 1
  case "$origin" in "$ENGINE_URL"|${ENGINE_URL%.git}) ;; *) return 1 ;; esac
  head="$(git -C "$repo" rev-parse --verify HEAD)" || return 1
  [ "$head" = "$ENGINE_SHA" ] || return 1
  status="$(git -C "$repo" status --porcelain=v1 --untracked-files=all)" || return 1
  [ -z "$status" ]
)
engine_pin_install() (
  engine_pin_git_env
  # Install only into a fresh destination, or reuse an exact clean checkout. Never rewrite another checkout.
  if [ -e "$ENGINE_DIR" ] || [ -L "$ENGINE_DIR" ]; then
    engine_pin_verify "$ENGINE_DIR" || die "Existing Engine must be clean, from Alta System OS ($ENGINE_URL) and at $ENGINE_SHA. Use a fresh Mac or resolve that checkout yourself."
  else
    local parent="${ENGINE_DIR%/*}" staged
    mkdir -p "$parent" || die "Cannot create Engine parent $parent."
    staged="$(mktemp -d "$parent/.engine-pinned.XXXXXXXX")" || die "Cannot stage pinned Engine in $parent."
    trap 'if [ -n "$staged" ]; then rm -rf "$staged"; fi' EXIT
    git -C "$staged" init --quiet &&
      git -C "$staged" remote add origin "$ENGINE_URL" &&
      { git -C "$staged" -c credential.helper= fetch --quiet --depth=1 --no-tags origin "$ENGINE_SHA" </dev/null 2>/dev/null ||
        { command -v gh >/dev/null 2>&1 && gh auth status --hostname github.com >/dev/null 2>&1 &&
          git -C "$staged" -c credential.helper= -c 'credential.https://github.com.helper=!gh auth git-credential' \
            fetch --quiet --depth=1 --no-tags origin "$ENGINE_SHA" </dev/null; }; } &&
      git -C "$staged" checkout --quiet --detach "$ENGINE_SHA" &&
      engine_pin_verify "$staged" || die "Cannot check out Engine $ENGINE_SHA from $ENGINE_URL. Check your network, or the release commit."
    [ ! -e "$ENGINE_DIR" ] && [ ! -L "$ENGINE_DIR" ] && mv -n "$staged" "$ENGINE_DIR" ||
      die "Cannot install pinned Engine at $ENGINE_DIR (already present or inaccessible)."
    engine_pin_verify "$ENGINE_DIR" || die "Pinned Engine at $ENGINE_DIR did not match after installation."
    staged=""
  fi
  ok "Engine verified at $ENGINE_SHA"
)
pilot_validate

# Idempotent block in ~/.zprofile between markers
ZPROFILE="$HOME/.zprofile"
write_zprofile_block() {
  local begin="# >>> alta-system >>>" end="# <<< alta-system <<<"
  touch "$ZPROFILE"
  if grep -qF "$begin" "$ZPROFILE"; then
    # drop the old block, keep everything else
    /usr/bin/sed -i '' "/$begin/,/$end/d" "$ZPROFILE"
  fi
  cat >> "$ZPROFILE" <<'EOF'
# >>> alta-system >>>
eval "$(/opt/homebrew/bin/brew shellenv)"
export PATH="$HOME/.local/bin:$HOME/.bun/bin:$PATH"
export HOMEBREW_NO_ANALYTICS=1
export HF_HUB_DISABLE_XET=1
# <<< alta-system <<<
EOF
}
# Known issues: docs/known-issues.md (rows quoted below by id). D1: Hugging Face downloads over plain HTTPS, the xet
# backend stalls at 0 B/s; set for this run and, through the block above, for every later shell.
export HF_HUB_DISABLE_XET=1

# ---------- Early welcome: independent of the Engine and all package installs ----------
WELCOME_PID=""; WELCOME_TMP=""; WELCOME_PY=""; WELCOME_STARTED=0
# BEGIN GENERATED WELCOME PAYLOAD
WELCOME_PAYLOAD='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'
# END GENERATED WELCOME PAYLOAD
welcome_stop() {
  if [ -n "$WELCOME_TMP" ]; then
    printf 'Installer finished. Check Terminal for the result, then continue in OpenClaw.\n' > "$WELCOME_TMP/status"
    [ -z "$WELCOME_PID" ] || kill "$WELCOME_PID" 2>/dev/null || true
    if [ -f "$WELCOME_TMP/server.pid" ]; then kill "$(cat "$WELCOME_TMP/server.pid")" 2>/dev/null || true; fi
    rm -rf "$WELCOME_TMP"
  fi
}
install_cleanup() { local rc=$?; welcome_stop; [ -z "${SUDO_KEEPALIVE:-}" ] || kill "$SUDO_KEEPALIVE" 2>/dev/null || true; return "$rc"; }
trap install_cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
welcome_server() {
  "$WELCOME_PY" "$WELCOME_TMP/install/onboarding/server.py" --page "$WELCOME_TMP/install/onboarding/journey/index.html" \
    --ready "$WELCOME_TMP/ready.json" --status "$WELCOME_TMP/status" --parent "$$" </dev/null >"$WELCOME_TMP/server.log" 2>&1 &
  echo "$!" > "$WELCOME_TMP/server.pid"
  local i
  for ((i=0; i<50; i++)); do [ ! -s "$WELCOME_TMP/ready.json" ] || return 0; sleep .1; done
  return 1
}
welcome_start() {
  [ "$WELCOME_STARTED" = 0 ] && [ "$TTY_OK" = 1 ] && [ "${ALTA_NO_WELCOME:-0}" != 1 ] || return 0
  [ -x /usr/bin/open ] && [ "$(uname -s)" = Darwin ] || return 0
  # /usr/bin/python3 is a CLT shim on a virgin Mac: do not trigger its installer dialog.
  WELCOME_PY="$(command -v python3 2>/dev/null || true)"
  [ -n "$WELCOME_PY" ] || return 0
  if [ "$WELCOME_PY" = /usr/bin/python3 ]; then xcode-select -p >/dev/null 2>&1 || return 0; fi
  "$WELCOME_PY" -c 'import http.server, secrets' </dev/null >/dev/null 2>&1 || return 0
  WELCOME_TMP="$(mktemp -d "${TMPDIR:-/tmp}/alta-welcome.XXXXXX")" || return 0
  # The static assets travel inside curl | bash. No private GitHub access, Node or Engine needed.
  if ! printf '%s' "$WELCOME_PAYLOAD" | "$WELCOME_PY" -c '
import base64,gzip,json,pathlib,sys
root=pathlib.Path(sys.argv[1])
for name,value in json.loads(gzip.decompress(base64.b64decode(sys.stdin.read()))).items():
    p=root/name; p.parent.mkdir(parents=True,exist_ok=True); p.write_bytes(base64.b64decode(value))
' "$WELCOME_TMP"; then welcome_stop; WELCOME_TMP=""; return 0; fi
  WELCOME_STARTED=1
  printf 'Preparing your universe\n' > "$WELCOME_TMP/status"
  (
    child=""
    trap '[ -z "$child" ] || kill "$child" 2>/dev/null; exit 0' TERM INT
    welcome_server || exit 0
    # Download/assemble the native shell alongside the machine setup and Claude sign-in.
    /bin/bash "$WELCOME_TMP/apps/onboarding/launch.sh" "$WELCOME_TMP/ready.json" >"$WELCOME_TMP/app.log" 2>&1 &
    child=$!
    if wait "$child"; then exit 0; fi
    child=""
    # A failed Electron launch may already have consumed its one-use token. Rotate it before browser fallback.
    kill "$(cat "$WELCOME_TMP/server.pid")" 2>/dev/null || true
    rm -f "$WELCOME_TMP/ready.json"
    welcome_server || exit 0
    url="$("$WELCOME_PY" -c 'import json,sys;print(json.load(open(sys.argv[1]))["url"])' "$WELCOME_TMP/ready.json")"
    /usr/bin/open "$url" >/dev/null 2>&1 || true
  ) </dev/null >/dev/null 2>&1 &
  WELCOME_PID=$!
}
# Snapshot once before plan, so apply/check cannot silently change the reviewed workflow selection.
welcome_selection() {
  local selected="" id
  if [ "$WELCOME_STARTED" = 1 ] && [ "${ALTA_NO_WELCOME:-0}" != 1 ]; then
    if ! selected="$("$WELCOME_PY" "$WELCOME_TMP/install/onboarding/server.py" --workflows "$HOME/.config/alta/onboarding.json" 2>/dev/null)"; then
      warn "Welcome answers could not be read; your agent will finish onboarding in chat"; return 0
    fi
  elif [ "${ANSWERS_IMPORTED:-0}" = 1 ]; then selected="$ANSWERS_WORKFLOWS"   # answered on the website, no app
  else return 0; fi
  for id in briefing remarkable ipad; do
    case ",$selected," in *",$id,"*) case ",$WORKFLOW_SELECTION," in *",$id,"*) ;; *) WORKFLOW_SELECTION="${WORKFLOW_SELECTION:+$WORKFLOW_SELECTION,}$id" ;; esac ;; esac
  done
  [ -z "$WORKFLOW_SELECTION" ] || PILOT_ARGS=(--with "$WORKFLOW_SELECTION")
}

# ---------- Onboarding answers (--answers / ALTA_ANSWERS): validated, then ~/.config/alta/onboarding.json ----------
# The journey (install/onboarding/journey) asks the onboarding questions on the website and puts the answers in the
# command. Only the known keys and values are accepted (same rules as install/onboarding/server.py validate()); the
# file is written 0600 and merged over earlier answers. The app journey and BOOTSTRAP.md then skip what is answered.
ANSWERS_IMPORTED=0; ANSWERS_WORKFLOWS=""
ANSWERS_FILE="$HOME/.config/alta/onboarding.json"
ANSWERS_PYCODE='
import base64, json, os, re, sys, tempfile
CHOICES = {"telegram": ("yes", "later"), "briefing": ("yes", "no"),
           "tablet": ("remarkable", "ipad", "none"), "import_ai": ("yes", "no")}
TEXT = {"daemon_name": 24, "briefing_time": 5, "briefing_topics": 1000, "first_priority": 140}
def bad(msg):
    print(msg, file=sys.stderr); sys.exit(3)
def check(data):
    if not isinstance(data, dict) or not data:
        bad("not a set of answers")
    if set(data) - set(CHOICES) - set(TEXT):
        bad("unknown field (only onboarding answers are accepted)")
    for k, v in data.items():
        if not isinstance(v, str) or not v.strip() or any(ord(c) < 32 and c != "\n" for c in v):
            bad("empty or invalid answer: " + k)
        if k in CHOICES and v not in CHOICES[k]:
            bad("not one of the offered options: " + k)
        if k in TEXT and len(v) > TEXT[k]:
            bad("answer too long: " + k)
        if k == "daemon_name" and v.strip().casefold() in ("altaïs", "altais"):
            bad("daemon_name: choose your own name")
        if k == "briefing_time" and not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", v):
            bad("briefing_time: use HH:MM")
    return {k: v.strip() for k, v in data.items()}
raw = sys.stdin.read().strip()
if not re.fullmatch(r"[A-Za-z0-9_-]{2,12000}", raw):
    bad("not base64url")
try:
    data = json.loads(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)).decode("utf-8"))
except (ValueError, UnicodeError):
    bad("not valid JSON")
data = check(data)
path = sys.argv[1]
try:
    with open(path, encoding="utf-8") as f:
        saved = check(json.load(f))
except (OSError, ValueError, SystemExit):
    saved = {}
saved.update(data)
os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
fd, tmp = tempfile.mkstemp(prefix=".onboarding-", dir=os.path.dirname(path))
try:
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(saved, f, ensure_ascii=False); f.write("\n"); f.flush(); os.fsync(f.fileno())
    os.replace(tmp, path)
finally:
    if os.path.exists(tmp): os.unlink(tmp)
print(",".join((["briefing"] if saved.get("briefing") == "yes" else []) +
               ([saved["tablet"]] if saved.get("tablet") in ("remarkable", "ipad") else [])))
'
answers_python() {   # a real Python 3, never the macOS CLT shim (it would open an install dialog)
  local py; py="$(command -v python3 2>/dev/null || true)"
  [ -n "$py" ] || return 1
  if [ "$py" = /usr/bin/python3 ]; then xcode-select -p >/dev/null 2>&1 || return 1; fi
  printf '%s' "$py"
}
answers_import() {   # once; called before the welcome app and again after Homebrew if Python was missing
  local py out rc=0
  [ -n "$ANSWERS_B64" ] && [ "$ANSWERS_IMPORTED" = 0 ] || return 0
  py="$(answers_python)" || return 0
  # stdin is the pipe (never the unread script); a rejected answer exits 3 with a one-line reason
  out="$(printf '%s' "$ANSWERS_B64" | "$py" -I -c "$ANSWERS_PYCODE" "$ANSWERS_FILE" 2>&1)" || rc=$?
  if [ "$rc" = 0 ]; then
    ANSWERS_IMPORTED=1; ANSWERS_WORKFLOWS="${out##*$'\n'}"
    ok "your answers from the journey: saved to $ANSWERS_FILE (not asked again)"
  else
    ANSWERS_IMPORTED=2   # tried; do not retry
    warn "answers in the command were ignored (${out##*$'\n'}); your Daemon asks these questions in chat"
  fi
}
answers_get() {   # answers_get KEY -> saved answer or nothing
  local py; py="$(answers_python)" && [ -f "$ANSWERS_FILE" ] || return 0
  "$py" -I -c 'import json,sys
try: v=json.load(open(sys.argv[1],encoding="utf-8")).get(sys.argv[2],"")
except Exception: v=""
print(v if isinstance(v,str) else "")' "$ANSWERS_FILE" "$1" </dev/null 2>/dev/null || true
}

# ---------- 0. Preflight ----------
step "Preflight"
[ "$(uname -s)" = "Darwin" ] || die "macOS only."
[ "$(uname -m)" = "arm64" ]  || die "Apple Silicon expected (got $(uname -m))."
[ "$(id -u)" -ne 0 ]         || die "Run as your admin user, not with sudo. The script asks for the password once."
id -Gn | tr ' ' '\n' | grep -qx admin || die "User $(whoami) is not an administrator."
ok "macOS $(sw_vers -productVersion), $(sysctl -n machdep.cpu.brand_string), user $(whoami)"
ok "Log: $LOG"
# Free disk: Homebrew, the OpenClaw app, models and the Engine need about 20 GB. Seen on a clean VM with 15 GB free:
# "No space left on device" at the OpenClaw app copy, then a cascade of warnings. Stop here instead.
MIN_FREE_GB="${ALTA_MIN_FREE_GB:-20}"
FREE_GB=$(df -k "$HOME" 2>/dev/null | awk 'NR==2{print int($4/1048576)}')
if [ -n "$FREE_GB" ] && [ "$FREE_GB" -lt "$MIN_FREE_GB" ]; then
  die "Only ${FREE_GB} GB free on the disk, ${MIN_FREE_GB} GB needed. Free some space, then run this command again."
fi
ok "Disk: ${FREE_GB:-?} GB free"
answers_import
welcome_start

echo "  Your Mac password is needed once (sleep settings, Homebrew, Tailscale)."
sudo -v || die "sudo refused."
# Keep the sudo timestamp valid until the script ends: refresh it every 50 s without ever asking (-n), stop when this
# script is gone. The loop reads and writes nothing of ours (safe under curl | bash; never holds the log pipe open).
( while kill -0 "$$" 2>/dev/null; do sudo -n true; sleep 50; done ) </dev/null >/dev/null 2>&1 &
SUDO_KEEPALIVE=$!
# install_cleanup also stops the ephemeral welcome server.
# Homebrew's first sudo in each brew run (utils/sudo.sh: `sudo --reset-timestamp`, then `sudo -n -k -l`) drops the
# timestamp above, so the Tailscale .pkg cask asked for the password a second time. That check is skipped when
# HOMEBREW_SUDO_CHECKED=1 (system_command.rb sudo_available?): set it, now that sudo -v has proven admin rights.
export HOMEBREW_SUDO_CHECKED=1

# ---------- 0b. Owner: alta-bootstrap asks it (install/bootstrap split, card 879231a2); env can pre-answer it ----------
# ALTA_OWNER / ALTA_GROUP go to alta-bootstrap as --slug/--group, so it asks nothing about them. Without them,
# alta-bootstrap plan asks once and its answer is read back from the plan output for apply (no second question).
ALTA_CFG="${ALTA_SYSTEM_TOML:-$HOME/.config/alta/system.toml}"
cfg_get() { [ -f "$ALTA_CFG" ] && sed -n "s/^$1 = \"\\(.*\\)\"\$/\\1/p" "$ALTA_CFG" | head -n1; }
OWNER="${ALTA_OWNER:-}"; OWNER_GROUP="${ALTA_GROUP:-}"
if [ -n "$OWNER" ] && [ -z "$OWNER_GROUP" ] && [ "$OWNER" = alta ] && [ "${ALTA_BOOTSTRAP_COMPANY:-0}" = 1 ]; then
  OWNER_GROUP=alta-system-os   # the company install's group (R-038 naming), not alta-os
fi

# ---------- 1. Machine identity ----------
step "Machine name"
if [ -z "$COMPUTER_NAME" ]; then
  ok "kept: $(scutil --get ComputerName) (set ALTA_COMPUTER_NAME to rename)"
else
  sudo scutil --set ComputerName  "$COMPUTER_NAME"
  sudo scutil --set HostName      "$HOST_NAME"
  sudo scutil --set LocalHostName "$HOST_NAME"
  ok "$COMPUTER_NAME ($HOST_NAME.local)"
fi

# ---------- 2. Server power settings (openclaw-core step 4, critical) ----------
step "Power: never sleep on AC, restart after power cut"
sudo pmset -c sleep 0 disksleep 0 autorestart 1 womp 1
pmset -g custom | awk '/AC Power/{f=1} f&&/ sleep |autorestart/{print "   " $0}'
ok "display still sleeps; the system does not"

# ---------- 3. Homebrew (also installs Xcode Command Line Tools) ----------
step "Homebrew"
if [ -x /opt/homebrew/bin/brew ]; then
  ok "already installed"
else
  NONINTERACTIVE=1 /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)" \
    || die "Homebrew install failed (see log)."
fi
eval "$(/opt/homebrew/bin/brew shellenv)"
export HOMEBREW_NO_ANALYTICS=1 HOMEBREW_NO_ENV_HINTS=1
xcode-select -p >/dev/null 2>&1 && ok "Command Line Tools: $(xcode-select -p)" || warn "Command Line Tools missing: run xcode-select --install"
write_zprofile_block
ok "PATH block written to ~/.zprofile"
brew update --quiet || warn "brew update failed"

# ---------- 4. Formulae ----------
step "CLI packages"
for f in $FORMULAE; do
  if brew list --formula "$f" >/dev/null 2>&1; then ok "$f"; else
    brew install --quiet "$f" && ok "$f (installed)" || warn "brew install $f failed"
  fi
done

# ---------- 5. GUI apps ----------
install_cask() {
  local c="$1"
  if brew list --cask "$c" >/dev/null 2>&1; then ok "$c"; else
    # bounded: a cask post-install step can hang with nobody at the screen (1password-cli's `op completion` sat in
    # dyld for 10+ min on a clean macOS 27.2 VM). brew and all its children are killed after CASK_TIMEOUT seconds.
    # Same process group as the script (no setpgrp): sudo inside brew must keep reading the password from the terminal.
    if perl -e '$t=shift; $p=fork; if(!$p){exec @ARGV} sub tree{my @k=($_[0]); for(split /\n/,`pgrep -P $_[0]`){push @k,tree($_)} @k}
         $SIG{ALRM}=sub{kill "KILL",tree($p); exit 124}; alarm $t; waitpid($p,0); exit($?>>8)' \
         "${CASK_TIMEOUT:-900}" brew install --cask --quiet "$c"; then ok "$c (installed)"
    elif brew list --cask "$c" >/dev/null 2>&1; then warn "$c installed, but its setup step did not finish (stopped after ${CASK_TIMEOUT:-900} s)"
    else warn "brew install --cask $c failed or timed out: install it later with 'brew install --cask $c'"; fi
  fi
}
if [ "${SKIP_GUI_APPS:-0}" != "1" ]; then
  step "Apps"
  for c in $CASKS_GUI; do install_cask "$c"; done
fi

# ---------- 5b. PATH directories searchable (card 06b6a2a6) ----------
# A root-owned 0700 /usr/local/bin (seen on the M4 Pro after 1Password's MCP link created it) makes every PATH lookup
# through it fail with EACCES instead of "not found": OpenClaw's onboarding stopped on "Codex detection failed".
# /usr/local and /usr/local/bin are repaired to the standard 755 (owner unchanged); any other unsearchable PATH
# directory is reported with the one command that fixes it.
path_dirs_unsearchable() { local d seen=" "
  for d in /usr/local /usr/local/bin $(printf '%s' "$PATH" | tr ':' ' '); do
    case "$seen" in *" $d "*) continue ;; esac; seen="$seen$d "
    [ -d "$d" ] && [ ! -x "$d" ] && printf '%s\n' "$d"
  done; return 0; }
step "PATH directories"
pd_bad="$(path_dirs_unsearchable)"
if [ -z "$pd_bad" ]; then ok "every PATH directory is searchable"
else
  for d in $pd_bad; do
    case "$d" in
      /usr/local|/usr/local/bin)
        sudo chmod 755 "$d" && [ -x "$d" ] && ok "$d was not searchable: set to 755 (owner unchanged)" \
          || warn "$d is not searchable: run 'sudo chmod 755 $d'" ;;
      *) warn "$d (in PATH) is not searchable: run 'sudo chmod 755 $d' or remove it from PATH" ;;
    esac
  done
fi

# ---------- 6. User Bun + gbrain (gbrain, gstack: user Bun, not OpenClaw's bundled one) ----------
step "Bun (user) and gbrain"
if [ -x "$HOME/.bun/bin/bun" ]; then ok "bun $("$HOME/.bun/bin/bun" --version)"; else
  curl -fsSL https://bun.sh/install | bash >/dev/null && ok "bun installed" || warn "bun install failed"
fi
export PATH="$HOME/.local/bin:$HOME/.bun/bin:$PATH"
# G3: the gbrain install step, pinned to the stable branch. alta-bootstrap S3 then runs one shared `gbrain serve --http`
# (G1); model names come from the gbrain config, not from script defaults (G2).
if command -v gbrain >/dev/null 2>&1; then ok "gbrain present"; else
  bun add -g "github:garrytan/gbrain#stable" && ok "gbrain installed" || warn "gbrain install failed"
fi

# ---------- OpenClaw app + CLI download (started in the background before the Claude Code sign-in) ----------
# Card 10ddaac5: nothing waits for the user. The app DMG and the CLI download while the user signs
# in to Claude in a second window; their own steps below then only report (or redo in the foreground if needed).
oc_app_install() {
  if [ -d /Applications/OpenClaw.app ]; then
    ok "already in /Applications"
  else
    # newest stable release with a Mac asset: name, URL and the sha256 GitHub publishes for it (one TSV line)
    asset="$(curl -fsSL --retry 3 'https://api.github.com/repos/openclaw/openclaw/releases?per_page=30' </dev/null \
      | jq -r '[.[] | select(.draft==false and .prerelease==false) | .assets[]
               | select(.name|test("^OpenClaw-[0-9.]+-arm64\\.dmg$"))][0] // empty
               | "\(.name)\t\(.browser_download_url)\t\(.digest // "")"')"
    name="$(printf '%s' "$asset" | cut -f1)"; url="$(printf '%s' "$asset" | cut -f2)"
    sum="$(printf '%s' "$asset" | cut -f3)"; sum="${sum#sha256:}"
    if [ -z "$url" ]; then
      warn "No arm64 DMG found (GitHub API unreachable or rate-limited?): download it from https://github.com/openclaw/openclaw/releases"
    else
      tmp="$(mktemp -d)"; mnt="$tmp/mnt"; mkdir "$mnt"; dmg="$tmp/$name"; app=""
      echo "  downloading $name"
      # each stage reports its own failure (the old single "download or mount failed" hid which one)
      dl_rc=0; curl -fL --retry 3 --retry-delay 3 --retry-all-errors --progress-bar -o "$dmg" "$url" </dev/null || dl_rc=$?
      if [ "$dl_rc" != 0 ]; then
        warn "OpenClaw app: download of $name failed (curl exit $dl_rc): download it from https://github.com/openclaw/openclaw/releases"
      elif [ -n "$sum" ] && [ "$(shasum -a 256 "$dmg" | cut -d' ' -f1)" != "$sum" ]; then
        warn "OpenClaw app: $name does not match GitHub's sha256 (incomplete download?): not installed, re-run this script"
      elif ! att="$(hdiutil attach -nobrowse -readonly -noautoopen -mountpoint "$mnt" "$dmg" </dev/null 2>&1)"; then
        warn "OpenClaw app: hdiutil could not mount $name: $(printf '%s' "$att" | tail -n1)"
      else
        app="$(find "$mnt" -maxdepth 1 -name '*.app' | head -n1)"
        if [ -z "$app" ]; then
          warn "OpenClaw app: no .app inside $name"
        elif codesign --verify --deep --strict "$app" 2>/dev/null && spctl --assess --type execute "$app" 2>/dev/null; then
          ditto "$app" "/Applications/$(basename "$app")" && ok "$(basename "$app") installed (signed, notarized)" \
            || warn "OpenClaw app: copy to /Applications failed"
        else
          warn "OpenClaw app failed the signature/Gatekeeper check: not installed"
        fi
        hdiutil detach -quiet "$mnt" </dev/null || hdiutil detach -force -quiet "$mnt" </dev/null || true
      fi
      rm -rf "$tmp"
    fi
  fi
}
oc_cli_install() {
  hash -r; command -v openclaw >/dev/null 2>&1 && return 0
  curl -fsSL --proto '=https' --tlsv1.2 https://openclaw.ai/install.sh | bash -s -- --no-onboard --no-prompt </dev/null
}
PREFETCH_PID=""; PREFETCH_LOG="$HOME/alta_system/.install-openclaw-prefetch.log"
prefetch_openclaw() {
  [ "${ALTA_NO_PREFETCH:-0}" = 1 ] && return 0
  [ -d /Applications/OpenClaw.app ] && command -v openclaw >/dev/null 2>&1 && return 0
  mkdir -p "$HOME/alta_system"
  ( [ "${SKIP_OPENCLAW_APP:-0}" = 1 ] || oc_app_install; oc_cli_install ) >"$PREFETCH_LOG" 2>&1 </dev/null &
  PREFETCH_PID=$!
  ok "OpenClaw app and CLI downloading in the background (log: $PREFETCH_LOG)"
}
prefetch_join() {
  [ -n "$PREFETCH_PID" ] || return 0
  if kill -0 "$PREFETCH_PID" 2>/dev/null; then echo "  waiting for the background OpenClaw download to finish"; fi
  wait "$PREFETCH_PID" 2>/dev/null || true; PREFETCH_PID=""
}

# ---------- 7. Claude Code (native installer, ~/.local/bin/claude), signed in and answering BEFORE OpenClaw ----------
# The OpenClaw model provider (step 11) may be your Claude subscription through this CLI: it must be installed, signed
# in and past its first interactive run first, or the provider setup loops on "Claude not connected".
# Card 6ab98a8a: the old step opened Claude Code's full-screen first run inside this script and
# waited for /exit; the install looked frozen and had to be killed. Now this script never opens Claude Code: it
# detects an existing sign-in, otherwise it tells you to run `claude` in a second Terminal window and checks every
# few seconds, continuing on its own as soon as Claude Code answers (or when you type skip). Every check is bounded
# and captured in a file, never read through a pipe a leftover child process could hold open.
answers_import  # retry after Homebrew supplied Python
if declare -F welcome_start >/dev/null; then welcome_start; fi  # retry after Homebrew supplied Python
step "Claude Code"
if [ -x "$HOME/.local/bin/claude" ]; then ok "$("$HOME/.local/bin/claude" --version </dev/null 2>/dev/null)"; else
  curl -fsSL https://claude.ai/install.sh | bash && ok "claude installed" || warn "Claude Code install failed"
fi
CLAUDE="$HOME/.local/bin/claude"; [ -x "$CLAUDE" ] || CLAUDE="$(command -v claude 2>/dev/null || true)"
# bounded SECS CMD...: stdout of CMD, at most SECS seconds (perl alarm: macOS has no timeout(1)); stdin closed
bounded() { local s="$1" out rc; shift; out="$(mktemp)"
  perl -e 'alarm shift; exec @ARGV' "$s" "$@" </dev/null >"$out" 2>/dev/null; rc=$?; cat "$out"; rm -f "$out"; return "$rc"; }
claude_signed_in() { bounded 30 "$CLAUDE" auth status --json | jq -e '.loggedIn == true' >/dev/null 2>&1; }
claude_first_run_done() { jq -e '.hasCompletedOnboarding == true' "$HOME/.claude.json" >/dev/null 2>&1; }
# one real answer, 120 s at most, run from $HOME
# a whole word OK: an error such as "OAuth token has expired" holds the letters "ok" and must not count as an answer
claude_answers() { ( cd "$HOME" && bounded 120 "$CLAUDE" -p --no-session-persistence "Reply with the single word OK" ) | grep -qiw 'ok'; }
claude_ready() { claude_signed_in && claude_first_run_done && claude_answers; }
CLAUDE_OK=0
CLAUDE_POLL="${ALTA_CLAUDE_POLL:-10}"; CLAUDE_WAIT="${ALTA_CLAUDE_WAIT:-1800}"
prefetch_openclaw
if [ -n "$CLAUDE" ] && [ -x "$CLAUDE" ]; then
  step "Claude Code sign-in (before the OpenClaw model provider)"
  claude_signed_in && echo "  signed in: checking that Claude Code answers (up to 2 min)"
  if claude_ready; then ok "signed in, and it answers"; CLAUDE_OK=1
  elif [ "$TTY_OK" != 1 ]; then
    warn "no terminal to wait for the Claude Code sign-in: run 'claude' once in Terminal, then re-run this script"
  else
    mkdir -p "$HOME/alta_system"
    tty_say() { printf '%s\n' "$*" >/dev/tty; }
    tty_say "  Claude Code is not signed in yet. Leave this window open, open a SECOND Terminal window (Cmd+N) and run:"
    tty_say ""
    tty_say "      cd ~/alta_system && claude"
    tty_say ""
    tty_say "  In it: pick a theme, sign in with your Claude account (the browser opens), accept, trust the folder."
    tty_say "  When its prompt appears, type /exit and close that window. This window checks every ${CLAUDE_POLL} s and"
    tty_say "  continues by itself. To continue without Claude Code, type skip and press Enter here."
    echo "  waiting for the Claude Code sign-in in a second Terminal window (cd ~/alta_system && claude)" >>"$LOG" 2>/dev/null || true
    waited=0; noted=0
    while :; do
      # macOS /bin/bash 3.2 returns 1 for both a read timeout and end of input: a failed read that took no time is
      # end of input (Ctrl-D); a timeout always takes the poll interval (>= 1 s)
      ans=""; rc=0; t0=$SECONDS
      IFS= read -r -t "$CLAUDE_POLL" ans </dev/tty || rc=$?
      if [ "$rc" != 0 ] && [ "$SECONDS" = "$t0" ]; then die "input closed (Ctrl-D?): run the same command again"; fi
      case "$ans" in skip|SKIP) warn "Claude Code not signed in: run 'claude' once, then re-run this script"; break ;; esac
      waited=$((waited + CLAUDE_POLL))
      if claude_signed_in; then
        if claude_first_run_done && claude_answers; then ok "signed in, and it answers"; CLAUDE_OK=1; break; fi
        if [ "$noted" = 0 ] && ! claude_first_run_done; then
          tty_say "  signed in; waiting for Claude Code's first run to finish (type /exit at its prompt)"; noted=1
        fi
      fi
      if [ "$waited" -ge "$CLAUDE_WAIT" ]; then
        warn "Claude Code still not answering after $((CLAUDE_WAIT / 60)) min: run 'claude' once, then re-run this script"; break
      fi
    done
  fi
fi

# ---------- 8. OpenClaw macOS app (latest stable arm64 DMG from GitHub releases, signature-checked) ----------
if [ "${SKIP_OPENCLAW_APP:-0}" != "1" ]; then
  step "OpenClaw app"
  prefetch_join
  if [ -d /Applications/OpenClaw.app ]; then ok "in /Applications"
  else oc_app_install; fi
fi

# ---------- 9. Folders ----------
step "Folders"
mkdir -p "$HOME/alta_system" "$HOME/.local/bin"
ok "~/alta_system, ~/.local/bin"

# ---------- 10. Alta System OS (public repository: no sign-in) ----------
# Before the public release the repository is private: a GitHub sign-in with access (`gh auth login`) is used if present.
ENGINE_DIR="$HOME/alta_system/alta-system/engine"
ENGINE_OK=0
if [ "${SKIP_BOOTSTRAP:-0}" != "1" ]; then
  step "Alta System OS"
  if [ -n "$ENGINE_SHA" ]; then
    engine_pin_install || exit 1
    ENGINE_OK=1
  elif [ -d "$ENGINE_DIR/.git" ]; then
    git -C "$ENGINE_DIR" pull --ff-only --quiet && ok "updated: $ENGINE_DIR" || warn "update failed (local changes?): $ENGINE_DIR"
    ENGINE_OK=1
  else
    mkdir -p "$(dirname "$ENGINE_DIR")"
    if git clone --quiet "$ENGINE_URL" "$ENGINE_DIR" </dev/null; then ok "cloned to $ENGINE_DIR"; ENGINE_OK=1
    else warn "cannot clone $ENGINE_URL (network?), then re-run"; fi
  fi
fi

# ---------- 11. OpenClaw: CLI, model provider (you choose and sign in), Gateway service, inference check ----------
# Docs: docs.openclaw.ai install/index, cli/onboard, cli/gateway. Every step checks first, so a re-run skips what is done.
OPENCLAW_OK=0
oc_find() { hash -r; command -v openclaw >/dev/null 2>&1 && return 0
  local p; p="$(npm prefix -g 2>/dev/null)/bin"; [ -x "$p/openclaw" ] && export PATH="$p:$PATH"; command -v openclaw >/dev/null 2>&1; }
gateway_up() { openclaw gateway status --require-rpc >/dev/null 2>&1; }
# Card 10ddaac5: Claude Code is signed in and answers (step 7), so OpenClaw reuses it with no question at all: defaults
# are chosen for the user (quickstart, Claude CLI, Gateway service, agent id main); every choice is editable later
# (openclaw configure). The interactive wizard below stays as the fallback, or on demand with ALTA_OPENCLAW_WIZARD=1.
oc_quick_onboard() {
  echo "  Setting up OpenClaw with your Claude subscription (no questions)."
  openclaw onboard --non-interactive --accept-risk --flow quickstart --auth-choice anthropic-cli \
    --install-daemon --agent-name main --skip-channels --skip-skills --skip-search --skip-hooks --skip-ui \
    --suppress-gateway-token-output </dev/null >>"$LOG" 2>&1
}
# Live check: one embedded agent turn (openclaw agent exec: temporary state dir, your ordinary config, the configured
# runtime, Claude CLI included). `models status --probe` needs the Gateway stopped and `models status --check` exits 1
# for Claude CLI sign-in ("indeterminate"; docs cli/models.md), so neither tells whether the model answers: both
# reopened the onboarding on every M4 Pro run although agent turns work. One short paid call (~0.1 USD).
# Card 3be798e3: a liveness check needs no tools and no workspace: the turn runs in an empty temp dir (--cwd, removed
# after) with every tool denied, and is bounded to 300 s; the JSON goes to a file, never through a held-open pipe.
OC_LIVE=0
oc_answers() {
  [ "$OC_LIVE" = 1 ] && return 0
  local d; d="$(mktemp -d)" || return 1
  ( cd "$d" && perl -e 'alarm shift; exec @ARGV' 300 openclaw agent exec --json --cwd "$d" --timeout 240 \
      --config-override '{"tools":{"deny":["*"]}}' "Reply with exactly: smoke-ok" </dev/null >"$d.json" 2>/dev/null )
  jq -e '(.final // "") | test("smoke-ok")' "$d.json" >/dev/null 2>&1 && OC_LIVE=1
  rm -rf "$d" "$d.json"
  [ "$OC_LIVE" = 1 ]
}
if [ "${SKIP_OPENCLAW_SETUP:-0}" != "1" ]; then
  step "OpenClaw CLI"
  prefetch_join
  if oc_find; then ok "$(openclaw --version 2>/dev/null | head -n1)"
  else
    curl -fsSL --proto '=https' --tlsv1.2 https://openclaw.ai/install.sh | bash -s -- --no-onboard --no-prompt \
      || warn "OpenClaw CLI install failed (see log)"
    oc_find && ok "installed: $(openclaw --version 2>/dev/null | head -n1)" || warn "openclaw not on PATH after install"
  fi

  if command -v openclaw >/dev/null 2>&1; then
    step "OpenClaw model provider (you choose it and sign in)"
    if openclaw models status --check >/dev/null 2>&1 || oc_answers; then ok "a model provider is already configured"
    elif [ "$CLAUDE_OK" = 1 ] && [ "${ALTA_OPENCLAW_WIZARD:-0}" != 1 ] && oc_quick_onboard; then
      ok "OpenClaw set up with your Claude subscription (no questions; change it later with 'openclaw configure')"
    elif [ "$TTY_OK" = 1 ]; then
      echo "  The OpenClaw setup opens on this terminal: pick your AI provider and sign in (browser or key, masked)."
      [ "$CLAUDE_OK" = 1 ] && echo "  Claude Code is already signed in on this Mac (step above), if you use your Claude subscription."
      echo "  It also installs the Gateway as a background service. Channels come next, in this script."
      # Talks to the terminal directly: nothing it shows (keys, sign-in codes) reaches the log.
      openclaw onboard --classic --flow quickstart --install-daemon --agent-name main \
        --skip-channels --skip-skills --skip-search --skip-hooks --skip-ui </dev/tty >/dev/tty 2>&1 \
        || warn "OpenClaw setup did not finish: re-run this script (it starts again here)"
    else
      warn "no terminal for the OpenClaw setup: run 'openclaw onboard --install-daemon', then re-run this script"
    fi

    # The engine (alta-bootstrap S1, skills mirror, automations) targets the agent id "main". --agent-name main keeps
    # it; an older run where the owner typed a display name (e.g. "Altaïs" became id "alta-s") is reported here.
    step "OpenClaw main agent id"
    if openclaw agents list --json 2>/dev/null | jq -e 'map(.id) | index("main")' >/dev/null 2>&1; then ok "agent main present"
    else warn "no agent with id 'main' (openclaw agents list): the engine installs into 'main'. Run 'openclaw agents add main --workspace ~/.openclaw/workspace' and move the channel bindings, or re-run the onboarding with --agent-name main"; fi

    step "OpenClaw Gateway service"
    if gateway_up; then ok "running"
    else
      openclaw gateway install >/dev/null 2>&1 || true      # installs and starts; an existing service stays as it is
      gateway_up || openclaw gateway start >/dev/null 2>&1 || true
      for _ in $(seq 1 30); do gateway_up && break; sleep 2; done
      gateway_up && ok "installed and running" || warn "Gateway not reachable: run 'openclaw gateway status' (and 'openclaw doctor')"
    fi

    step "OpenClaw inference check (one live agent turn)"
    for attempt in 1 2; do
      if oc_answers; then ok "the model answers"; OPENCLAW_OK=1; break; fi
      if [ "$attempt" = 1 ] && [ "$TTY_OK" = 1 ]; then
        echo "  The model did not answer. The OpenClaw setup opens again: choose or re-sign the provider."
        openclaw onboard --classic --flow quickstart --install-daemon --agent-name main \
          --skip-channels --skip-skills --skip-search --skip-hooks --skip-ui </dev/tty >/dev/tty 2>&1 || true
      fi
    done
    [ "$OPENCLAW_OK" = 1 ] || warn "inference check failed: run 'openclaw agent exec \"Reply with exactly: smoke-ok\"' to see why, then re-run this script"
  fi
fi

# ---------- 12. Telegram: your bot and your group (or "skip") ----------
# O2 (known issues): the owner types the token here; no agent-driven setup tool is involved.
# The bot token is read hidden from the terminal, kept in a shell variable (never exported, echoed, logged or written
# by this script), stored in OpenClaw's secret store through stdin, and referenced from the config as a store SecretRef.
# Bot API calls pass the URL to curl on stdin (--config -), so the token never appears in a process list.
# The token is in the environment of exactly two commands, each for its own run: `openclaw channels add --use-env`
# (which validates it there) and `alta-bootstrap apply` (which pops it at start). An inherited one is dropped first.
unset TELEGRAM_BOT_TOKEN
TG_API="${ALTA_TELEGRAM_API:-https://api.telegram.org}"
TG_TOKEN=""; TG_GROUP=""; TG_SKIP=0
tg_call() {   # tg_call METHOD [key=value ...] -> JSON on stdout; the token only travels on curl's stdin
  local m="$1"; shift
  local args=(); for kv in "$@"; do args+=(--data-urlencode "$kv"); done
  printf 'url = "%s/bot%s/%s"\n' "$TG_API" "$TG_TOKEN" "$m" | curl -sS --max-time 20 --config - "${args[@]}" 2>/dev/null
}
tg_say() { printf '%s\n' "$*" >/dev/tty; }
if [ "${SKIP_OPENCLAW_SETUP:-0}" != "1" ] && command -v openclaw >/dev/null 2>&1; then
  step "Telegram (your agents' chat)"
  if [ "$(cfg_get telegram)" = "skip" ]; then
    TG_SKIP=1; ok "skipped earlier (to add it: remove telegram = \"skip\" from $ALTA_CFG and re-run)"
  elif [ -n "$(cfg_get telegram_group)" ] && openclaw config get channels.telegram.botToken >/dev/null 2>&1; then
    TG_GROUP="$(cfg_get telegram_group)"; ok "bot configured, group $TG_GROUP (topics: alta-bootstrap)"
  elif [ "$(answers_get telegram)" = later ]; then
    TG_SKIP=1; ok "later (your answer in the journey): your agent sets Telegram up with you when you ask"
  elif [ "${ALTA_TELEGRAM:-later}" != ask ]; then
    # Card 10ddaac5: not during the install; your agent sets Telegram up with you afterwards (it can drive the browser).
    # ALTA_TELEGRAM=ask keeps the old in-script setup.
    TG_SKIP=1; ok "later: your agent sets Telegram up with you after the install"
  elif [ "$TTY_OK" != 1 ]; then
    warn "no terminal for the Telegram setup: re-run this script in Terminal (or answer skip there)"
  else
    tg_say "  Create a bot with @BotFather in Telegram (/newbot) and paste its token here (hidden), or type skip."
    while :; do
      printf '  Bot token (or skip): ' >/dev/tty; IFS= read -rs TG_TOKEN </dev/tty || die "input closed (Ctrl-D?): run the same command again"; printf '\n' >/dev/tty
      case "$TG_TOKEN" in skip|SKIP) TG_TOKEN=""; TG_SKIP=1; break ;; "") continue ;; esac
      me="$(tg_call getMe)"
      if [ "$(printf '%s' "$me" | jq -r '.ok // false' 2>/dev/null)" = true ]; then
        TG_BOT_ID="$(printf '%s' "$me" | jq -r '.result.id')"; TG_BOT="$(printf '%s' "$me" | jq -r '.result.username')"
        ok "bot @$TG_BOT"; break
      fi
      tg_say "  Telegram refused that token. Paste it again, or type skip."
    done
    if [ "$TG_SKIP" = 1 ]; then ok "Telegram skipped: your agents run without topics"
    else
      tg_say ""
      tg_say "  Now, in Telegram:"
      tg_say "    1. Create a group. In its settings, turn on Topics."
      tg_say "    2. Add @$TG_BOT to the group and make it an admin with 'Manage topics'."
      tg_say "    3. Send any message in the group (e.g. hello)."
      while [ -z "$TG_GROUP" ]; do
        printf '  Press Enter when done (or paste the group chat id, -100...): ' >/dev/tty; IFS= read -r ans </dev/tty || die "input closed (Ctrl-D?): run the same command again"
        if [ -n "$ans" ]; then cand="$ans"
        else   # getUpdates: forum supergroups the bot has seen (messages or its own admin change)
          upd="$(tg_call getUpdates 'allowed_updates=["message","my_chat_member"]')"
          if [ "$(printf '%s' "$upd" | jq -r '.ok // false' 2>/dev/null)" != true ]; then
            tg_say "  Cannot read the bot's updates (already used by a running Gateway?): paste the group chat id instead."; continue; fi
          cands="$(printf '%s' "$upd" | jq -r '
            [.result[]? | (.message.chat // .my_chat_member.chat) | select(.type=="supergroup")
             | "\(.id)\t\(.title // "")\t\(.is_forum // false)"] | unique | .[]' 2>/dev/null)"
          n="$(printf '%s' "$cands" | grep -c . || true)"
          if [ "$n" = 0 ]; then tg_say "  No group seen yet: check steps 1-3 (send a message after adding the bot), then Enter."; continue; fi
          if [ "$n" = 1 ]; then cand="$(printf '%s' "$cands" | cut -f1)"
          else
            tg_say "  Groups seen by the bot:"; printf '%s\n' "$cands" | awk -F'\t' '{printf "    %d. %s (%s)\n", NR, $2, $1}' >/dev/tty
            printf '  Number: ' >/dev/tty; IFS= read -r k </dev/tty || die "input closed (Ctrl-D?): run the same command again"
            cand="$(printf '%s\n' "$cands" | sed -n "${k:-0}p" | cut -f1)"
          fi
        fi
        case "$cand" in -100[0-9]*) ;; *) tg_say "  '$cand' is not a supergroup id (-100...)."; continue ;; esac
        chat="$(tg_call getChat "chat_id=$cand")"
        if [ "$(printf '%s' "$chat" | jq -r '.result.is_forum // false' 2>/dev/null)" != true ]; then
          tg_say "  Group $cand: Topics are off (or the bot is not in it). Turn on Topics, then Enter."; continue; fi
        mem="$(tg_call getChatMember "chat_id=$cand" "user_id=$TG_BOT_ID")"
        if [ "$(printf '%s' "$mem" | jq -r '(.result.status=="creator") or (.result.status=="administrator" and (.result.can_manage_topics // false))' 2>/dev/null)" != true ]; then
          tg_say "  @$TG_BOT is not an admin with 'Manage topics' in that group. Fix it, then Enter."; continue; fi
        TG_GROUP="$cand"
        TG_TITLE="$(printf '%s' "$chat" | jq -r '.result.title // ""' | tr -d '\000-\037\177')"
      done
      ok "group '$TG_TITLE' ($TG_GROUP): topics on, @$TG_BOT admin with Manage topics"

      # Who may talk to the agents (groupAllowFrom): the last human sender in the group, confirmed by the user.
      # Done before the channel is enabled: once the Gateway polls the bot, getUpdates is no longer ours to read.
      TG_OWNER_ID=""
      while [ -z "$TG_OWNER_ID" ]; do
        snd="$(tg_call getUpdates | jq -r --arg c "$TG_GROUP" '[.result[]? | .message | select(.chat.id|tostring==$c)
              | .from | select((.is_bot // false) | not)
              | "\(.id)\t\([.first_name, .last_name] | map(select(. != null)) | join(" "))\t\(.username // "")"] | last // empty' 2>/dev/null \
              | tr -d '\000-\010\013-\037\177')"
        if [ -n "$snd" ]; then
          sid="$(printf '%s' "$snd" | cut -f1)"; sname="$(printf '%s' "$snd" | cut -f2)"; suser="$(printf '%s' "$snd" | cut -f3)"
          printf '  Last message in the group from: %s%s (Telegram id %s). Is this you? [Y/n] ' \
            "${sname:-?}" "${suser:+ @$suser}" "$sid" >/dev/tty
          IFS= read -r a </dev/tty || die "input closed (Ctrl-D?): run the same command again"
          case "$a" in n|N|no|No|non|Non) ;; *) TG_OWNER_ID="$sid"; break ;; esac
        fi
        printf '  Send a message in the group yourself, then press Enter (or paste your Telegram user id, or type skip): ' >/dev/tty
        IFS= read -r ans </dev/tty || die "input closed (Ctrl-D?): run the same command again"
        case "$ans" in
          "") ;;
          skip|SKIP) warn "no Telegram user allowed in the group yet: set channels.telegram.groupAllowFrom to your id"; break ;;
          *[!0-9]*) tg_say "  '$ans' is not a Telegram user id (digits only)." ;;
          *) TG_OWNER_ID="$ans" ;;
        esac
      done
      [ -n "$TG_OWNER_ID" ] && ok "you: Telegram user $TG_OWNER_ID"

      # Into OpenClaw: secret store (stdin) -> store SecretRef in the config -> channel enabled (--use-env validates)
      if printf '%s' "$TG_TOKEN" | openclaw secrets store set TELEGRAM_BOT_TOKEN --kind secret --value-file - >/dev/null 2>&1; then
        ok "token saved in OpenClaw's secret store (TELEGRAM_BOT_TOKEN)"
      else warn "could not save the token in OpenClaw's secret store"; fi
      ref_cur="$(openclaw config get channels.telegram.botToken --json 2>/dev/null || true)"
      if [ -z "$ref_cur" ]; then
        openclaw config set channels.telegram.botToken --ref-provider default --ref-source store --ref-id TELEGRAM_BOT_TOKEN >/dev/null 2>&1 \
          && ok "config: channels.telegram.botToken -> store SecretRef" || warn "could not set the botToken SecretRef"
      elif printf '%s' "$ref_cur" | jq -e '.source=="store" and .id=="TELEGRAM_BOT_TOKEN"' >/dev/null 2>&1; then ok "botToken SecretRef already set"
      else warn "channels.telegram.botToken already holds another value: left as it is (check it with openclaw config get)"; fi
      TELEGRAM_BOT_TOKEN="$TG_TOKEN" openclaw channels add --channel telegram --use-env >/dev/null 2>&1 \
        && ok "Telegram channel enabled" || warn "openclaw channels add --channel telegram failed"
      openclaw config get "channels.telegram.groups.$TG_GROUP" >/dev/null 2>&1 \
        || { openclaw config set "channels.telegram.groups.$TG_GROUP" '{"requireMention": false}' --strict-json >/dev/null 2>&1 \
             && ok "group $TG_GROUP allowed (no @mention needed in your topics)"; }
      if [ -n "${TG_OWNER_ID:-}" ] && ! openclaw config get channels.telegram.groupAllowFrom >/dev/null 2>&1; then
        openclaw config set channels.telegram.groupAllowFrom "[\"$TG_OWNER_ID\"]" --strict-json >/dev/null 2>&1 \
          && ok "you (Telegram user $TG_OWNER_ID) may talk to your agents in the group"
      fi
      sleep 3   # config hot reload starts the channel
      openclaw channels status --channel telegram --probe 2>/dev/null | sed -n '1,6p' | sed 's/^/   /'
    fi
  fi
fi

# ---------- 13. alta-bootstrap: owner name, group, core repo, core agents, Telegram topics ----------
BOOTSTRAP="$ENGINE_DIR/scripts/install/alta-bootstrap"
PY="$(brew --prefix python@3.13 2>/dev/null)/bin/python3.13"
[ -x "$PY" ] || PY="python3"
# Card 10ddaac5: local-first. The owner's repos stay on this Mac; the Guardian offers the private GitLab hosting
# later (ALTA_HOSTING=gitlab keeps the old behaviour: group and core created and pushed now).
export ALTA_HOSTING="${ALTA_HOSTING:-later}"
BOOT_ARGS=()
if declare -F welcome_selection >/dev/null; then welcome_selection; fi
bootstrap_run() {
  if [ -n "$ENGINE_SHA" ]; then
    engine_pin_verify "$ENGINE_DIR" || die "Pinned Engine changed since checkout; expected clean $ENGINE_SHA."
  fi
  PYTHONDONTWRITEBYTECODE=1 "$PY" "$BOOTSTRAP" "$@" ${PILOT_ARGS[@]+"${PILOT_ARGS[@]}"}
}
[ -n "${OWNER:-}" ] && BOOT_ARGS+=(--slug "$OWNER")
[ -n "${OWNER:-}" ] && [ -n "${OWNER_GROUP:-}" ] && BOOT_ARGS+=(--group "$OWNER_GROUP")
BOOT_RC=""   # empty: not run; 0: apply finished; other: apply stopped
if [ "${SKIP_BOOTSTRAP:-0}" = "1" ]; then
  echo; echo "SKIP_BOOTSTRAP=1: run $BOOTSTRAP plan when ready."
elif [ ! -f "$BOOTSTRAP" ]; then
  [ -z "$ENGINE_SHA" ] || die "Expected alta-bootstrap is absent in pinned Engine $ENGINE_SHA."
  warn "alta-bootstrap not available (the Alta System OS download did not complete): fix it, then run this command again"
elif [ ! -r /dev/tty ]; then
  [ -z "$ENGINE_SHA" ] || die "Run the pinned install in a Terminal window."
  warn "no terminal for alta-bootstrap: run '$PY $BOOTSTRAP plan' in a Terminal window"
else
  # Telegram answers for O7 (recorded in system.toml); the token goes to apply only, in its env, for O8
  if [ "$TG_SKIP" = 1 ]; then export ALTA_TELEGRAM=skip; elif [ -n "$TG_GROUP" ]; then export ALTA_TELEGRAM_GROUP="$TG_GROUP"; fi
  step "alta-bootstrap plan (changes nothing; asks your owner name and GitLab group if not known yet)"
  plan_out="$(mktemp)"
  bootstrap_run plan ${BOOT_ARGS[@]+"${BOOT_ARGS[@]}"} </dev/tty | tee "$plan_out"
  plan_rc=$?
  if [ "$plan_rc" != 0 ] && [ -n "$ENGINE_SHA" ]; then
    rm -f "$plan_out"
    die "Pinned alta-bootstrap plan failed (exit $plan_rc); no apply attempted."
  fi
  # The answers given to plan go to apply as --slug/--group, so apply does not ask them again
  if [ -z "${OWNER:-}" ] || [ -z "${OWNER_GROUP:-}" ]; then
    read -r p_slug p_group < <(sed -n 's/.*O1 owner *slug \([a-z][a-z0-9]*\), group \([a-z0-9._-]*[a-z0-9]\).*/\1 \2/p' "$plan_out" | head -n1) || true
    if [ -n "${p_slug:-}" ] && [ -n "${p_group:-}" ]; then
      OWNER="$p_slug"; OWNER_GROUP="$p_group"; BOOT_ARGS=(--slug "$OWNER" --group "$OWNER_GROUP")
      case "$OWNER" in alta|altasystem) export ALTA_BOOTSTRAP_COMPANY=1 ;; esac   # confirmed in plan (O1 is OK)
    fi
  fi
  rm -f "$plan_out"
  printf '\nApply this plan now? It creates your group repos, config and core agents. [Y/n] ' >/dev/tty
  IFS= read -r answer </dev/tty || answer=n
  case "$answer" in
    n|N|no|non)
      if [ -n "$ENGINE_SHA" ]; then echo "Not applied. Rerun the same pinned installer command when ready."
      else echo "Not applied. Run '$PY $BOOTSTRAP apply' when ready."; fi ;;
    *) step "alta-bootstrap apply (asks: group creation if missing, your name, language, time zone, agents' model)"
      # Not exec'd: the verification below runs after it. The token is in apply's environment only, then dropped.
      if [ -n "$TG_TOKEN" ]; then TELEGRAM_BOT_TOKEN="$TG_TOKEN" bootstrap_run apply --yes ${BOOT_ARGS[@]+"${BOOT_ARGS[@]}"} </dev/tty
      else bootstrap_run apply --yes ${BOOT_ARGS[@]+"${BOOT_ARGS[@]}"} </dev/tty; fi
      BOOT_RC=$?
      [ "$BOOT_RC" = 0 ] || warn "alta-bootstrap apply stopped (exit $BOOT_RC): read its FAIL line above, fix it, run this command again" ;;
  esac
fi
TG_TOKEN=""

# ---------- 13b. Post-install questions for the main agent (card 10ddaac5) ----------
# The settings that are not needed to run (agent name, backup check, Telegram, morning brief, priorities) are asked by
# the main agent in chat, one at a time, and each question is deleted once answered. Never overwrites an existing file.
OC_WS="$HOME/.openclaw/workspace"
if [ -d "$OC_WS" ] && [ ! -f "$OC_WS/.alta-onboarding-done" ]; then
  if [ ! -f "$OC_WS/BOOTSTRAP.md" ] || ! grep -q 'Alta: first conversation' "$OC_WS/BOOTSTRAP.md" 2>/dev/null; then
    ONBOARDING_SOURCE="$ENGINE_DIR/install/onboarding/BOOTSTRAP.md"
    if [ -n "${WELCOME_TMP:-}" ] && [ -f "$WELCOME_TMP/install/onboarding/BOOTSTRAP.md" ]; then ONBOARDING_SOURCE="$WELCOME_TMP/install/onboarding/BOOTSTRAP.md"; fi
    if cp "$ONBOARDING_SOURCE" "$OC_WS/BOOTSTRAP.md.tmp" 2>/dev/null; then
      mv "$OC_WS/BOOTSTRAP.md.tmp" "$OC_WS/BOOTSTRAP.md"; touch "$OC_WS/.alta-onboarding-done"
      ok "your agent will ask its last questions in the chat (BOOTSTRAP.md)"
    else rm -f "$OC_WS/BOOTSTRAP.md.tmp"; warn "onboarding questions missing from $ENGINE_DIR/install/onboarding: run this script again"; fi
  fi
fi

# ---------- 14. Verification: what works now, checked live ----------
step "Verification"
VER_FAIL=0
vline() { if [ "$2" = ok ]; then printf '  %s[ok]%s   %s\n' "$c_green" "$c_off" "$1"
          elif [ "$2" = skip ]; then printf '  [--]   %s\n' "$1"
          else printf '  %s[FAIL]%s %s  -> %s\n' "$c_red" "$c_off" "$1" "$3"; VER_FAIL=$((VER_FAIL + 1)); fi; }
missing=""
for cmd in brew git gh uv node python3.13 jq ollama ffmpeg bun gbrain claude openclaw; do
  command -v "$cmd" >/dev/null 2>&1 || [ -x "$HOME/.local/bin/$cmd" ] || missing="$missing $cmd"
done
[ -z "$missing" ] && vline "tools installed" ok || vline "tools installed" fail "missing:$missing (see the warnings)"
pd_bad="$(path_dirs_unsearchable)"
[ -z "$pd_bad" ] && vline "PATH directories searchable" ok || vline "PATH directories searchable" fail "sudo chmod 755 $(printf '%s' "$pd_bad" | tr '\n' ' ')"
if [ "${SKIP_BOOTSTRAP:-0}" = 1 ]; then vline "Alta System OS" skip
elif [ "$ENGINE_OK" = 1 ] && [ -f "$BOOTSTRAP" ]; then vline "Alta System OS at $ENGINE_DIR" ok
else vline "Alta System OS" fail "check your network, then run this command again"; fi
if [ "${SKIP_OPENCLAW_SETUP:-0}" = 1 ]; then vline "OpenClaw" skip
else
  command -v openclaw >/dev/null 2>&1 && gateway_up && vline "OpenClaw Gateway running" ok \
    || vline "OpenClaw Gateway running" fail "openclaw gateway status; openclaw doctor"
  [ "$OPENCLAW_OK" = 1 ] && vline "model provider answers" ok || vline "model provider answers" fail "openclaw agent exec \"Reply with exactly: smoke-ok\""
  if [ "$TG_SKIP" = 1 ]; then vline "Telegram" skip
  elif command -v openclaw >/dev/null 2>&1 && openclaw config get channels.telegram.botToken >/dev/null 2>&1; then vline "Telegram bot configured" ok
  else vline "Telegram bot configured" fail "run this command again (it asks for the bot token)"; fi
fi
if [ -z "$BOOT_RC" ]; then
  if [ -n "$ENGINE_SHA" ]; then vline "pinned alta-bootstrap apply" fail "not applied; rerun the same command"
  else vline "alta-bootstrap apply" skip; fi
elif [ "$BOOT_RC" = 0 ]; then
  chk="$(bootstrap_run check </dev/null 2>&1 | grep '^== summary' | tail -n1)"
  check_rc=$?
  if [ "$check_rc" != 0 ] && [ -n "$ENGINE_SHA" ]; then
    vline "pinned alta-bootstrap check" fail "exit $check_rc; rerun the same command for details"
  else case "$chk" in *" 0 DIFF, 0 FAIL"*) vline "alta-bootstrap check: ${chk#== summary: }" ok ;;
    *) vline "alta-bootstrap check: ${chk:-no summary}" fail "$PY $BOOTSTRAP plan (shows what is left)" ;; esac
  fi
else vline "alta-bootstrap apply" fail "exit $BOOT_RC: fix its FAIL line, run this command again"; fi

printf '\n'
if [ "$VER_FAIL" = 0 ]; then printf '%s==> Done in %s.%s\n\n' "$c_green" "$(elapsed)" "$c_off"
  alta_trait 0 "Alta System: this Mac is ready."
else printf '%s==> Finished in %s with %d check(s) to fix (above).%s Run the same command again after fixing:\n' "$c_yellow" "$(elapsed)" "$VER_FAIL" "$c_off"
  printf '    finished steps are checked and skipped.\n\n'
fi
if [ -n "$WARNINGS" ]; then printf '%sWarnings:%s%b\n' "$c_yellow" "$c_off" "$WARNINGS"; fi
printf '\nLog: %s\n' "$LOG"

cat <<'EOF'

After the install (need you, outside this Terminal; none blocks your agents):
  1. Open a new Terminal window (loads the PATH). Optional: gh auth login, then gh auth setup-git.
  2. Open OpenClaw (/Applications) once and allow the macOS permissions it asks for.
  3. Open Tailscale and sign in to the tailnet.
  4. Open 1Password, sign in, then Settings > Developer > "Integrate with 1Password CLI".
  5. claude   (sign in to Claude Code once)
  6. System Settings > Privacy & Security > FileVault: on (keep the recovery key in 1Password).
     Optional, for a headless server: General > Sharing > Remote Login / Screen Sharing.
  7. To run alta-bootstrap again later, yourself, in a Terminal (not as an agent background job; one run at a time):
       ~/alta_system/alta-system/engine/scripts/install/alta-bootstrap plan    (then: apply, and check for drift)
     For a pinned release, rerun the same installer command with the same Engine SHA and module selection.
EOF

[ -z "$ENGINE_SHA" ] || [ "$VER_FAIL" = 0 ] || exit 1
exit 0
}
