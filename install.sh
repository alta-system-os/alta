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
  "$WELCOME_PY" "$WELCOME_TMP/install/onboarding/server.py" --page "$WELCOME_TMP/views/galaxy/site/welcome.html" \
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
  [ "$WELCOME_STARTED" = 1 ] && [ "${ALTA_NO_WELCOME:-0}" != 1 ] || return 0
  if ! selected="$("$WELCOME_PY" "$WELCOME_TMP/install/onboarding/server.py" --workflows "$HOME/.config/alta/onboarding.json" 2>/dev/null)"; then
    warn "Welcome answers could not be read; your agent will finish onboarding in chat"; return 0
  fi
  for id in briefing remarkable ipad; do
    case ",$selected," in *",$id,"*) case ",$WORKFLOW_SELECTION," in *",$id,"*) ;; *) WORKFLOW_SELECTION="${WORKFLOW_SELECTION:+$WORKFLOW_SELECTION,}$id" ;; esac ;; esac
  done
  [ -z "$WORKFLOW_SELECTION" ] || PILOT_ARGS=(--with "$WORKFLOW_SELECTION")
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
