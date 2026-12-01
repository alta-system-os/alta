# First message (OpenClaw.app chat path)

The usual path is the one-line installer (`curl -fsSL https://os.altasystem.ai/install | bash`). This page is the
alternative for an owner who already has the signed OpenClaw.app set up (AI connected): paste the text below as the
first message of the dashboard chat. Alta System OS is public, so no sign-in is needed to fetch it.
After the clone, the agent installs `templates/onboarding/BOOTSTRAP.md` and the `alta-onboarding` skill from the
checkout and follows them.

```text
Install Alta System OS on this Mac. Steps:
1. Check the tools: xcode-select -p, command -v brew, command -v python3.13. If Apple's command line tools are missing, run xcode-select --install and tell me to click "Install". If Homebrew is missing, give me the official command to paste in Terminal (it asks for my Mac password there, never in this chat). Then: brew install python@3.13.
2. Clone Alta System OS: git clone https://github.com/alta-system-os/alta ~/alta_system/alta-system/engine
3. Copy ~/alta_system/alta-system/engine/templates/onboarding/BOOTSTRAP.md to the root of your workspace (it replaces the current BOOTSTRAP.md) and the folder ~/alta_system/alta-system/engine/templates/onboarding/skills/alta-onboarding into the skills/ folder of your workspace.
4. Read that BOOTSTRAP.md and follow it to the end. Never run sudo, and apply nothing without my go.
```
