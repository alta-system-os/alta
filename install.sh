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
step() { STEP_N=$((STEP_N + 1)); printf '\n%s==> [%02d] %s%s  (%s)\n' "$c_blue" "$STEP_N" "$*" "$c_off" "$(elapsed)"; }
ok()   { printf '%s  ok%s %s\n' "$c_green" "$c_off" "$*"; }
warn() { printf '%s  !!%s %s\n' "$c_yellow" "$c_off" "$*"; WARNINGS="${WARNINGS}\n  - $*"; }
die()  { printf '%s  FAIL%s %s\n' "$c_red" "$c_off" "$*"
         printf '  Fix the cause, then run the same command again: finished steps are checked and skipped.\n  Log: %s\n' "$LOG"
         exit 1; }
WARNINGS=""
TTY_OK=0; { [ -r /dev/tty ] && [ -w /dev/tty ]; } && TTY_OK=1

# ---------- Client pilot release ----------
# An immutable commit from Alta's Engine repository, not a branch, tag or arbitrary repository URL.
# Default: the current approved release, Engine v0.2.2 (seed pin alta-system/workflows v0.2.1). ALTA_ENGINE_SHA
# overrides it with another approved commit; ALTA_ENGINE_SHA= (set and empty) installs the Engine's default branch
# unpinned (Alta System's own tests). SKIP_BOOTSTRAP=1 without ALTA_ENGINE_SHA stops before the Engine: no pin then.
ENGINE_SHA_RELEASE="57b05eb09f33918a9379d18e8ae9a7f4738b13b5"
ENGINE_SHA="${ALTA_ENGINE_SHA-$ENGINE_SHA_RELEASE}"
if [ "${SKIP_BOOTSTRAP:-0}" = 1 ] && [ -z "${ALTA_ENGINE_SHA+x}" ]; then ENGINE_SHA=""; fi
ALTA_REPO="${ALTA_REPO:-altasystem-ai/alta-system-os}"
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

echo "  Your Mac password is needed once (sleep settings, Homebrew, Tailscale)."
sudo -v || die "sudo refused."
# Keep the sudo timestamp valid until the script ends: refresh it every 50 s without ever asking (-n), stop when this
# script is gone. The loop reads and writes nothing of ours (safe under curl | bash; never holds the log pipe open).
( while kill -0 "$$" 2>/dev/null; do sudo -n true; sleep 50; done ) </dev/null >/dev/null 2>&1 &
SUDO_KEEPALIVE=$!
trap 'kill "$SUDO_KEEPALIVE" 2>/dev/null' EXIT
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
    if cp "$ENGINE_DIR/install/onboarding/BOOTSTRAP.md" "$OC_WS/BOOTSTRAP.md.tmp" 2>/dev/null; then
      mv "$OC_WS/BOOTSTRAP.md.tmp" "$OC_WS/BOOTSTRAP.md"; touch "$OC_WS/.alta-onboarding-done"
      ok "your agent will ask its last questions in the chat (BOOTSTRAP.md)"
    else rm -f "$OC_WS/BOOTSTRAP.md.tmp"; warn "onboarding questions missing from $ENGINE_DIR/install/onboarding: run this script again"; fi
  fi
fi

# ---------- 13c. Welcome tour (card 10ddaac5): the galaxy greets the owner, then the main agent takes over in chat ----------
WELCOME="$HOME/.local/share/galaxy/site/welcome.html"
if [ -f "$WELCOME" ] && [ "$TTY_OK" = 1 ] && [ "${ALTA_NO_WELCOME:-0}" != 1 ]; then
  /usr/bin/open "$WELCOME" >/dev/null 2>&1 && ok "your galaxy opens in the browser: a one-minute tour, then talk to your agent in the OpenClaw app"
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
