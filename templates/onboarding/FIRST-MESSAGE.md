# First message (OpenClaw.app chat path)

The owner installs the signed OpenClaw.app, finishes its setup screen (AI connected), then pastes the text below as
the first message of the dashboard chat. It is inline on purpose: the engine is private on GitLab, so nothing Alta
can be fetched before the owner's GitLab sign-in, and the steps up to the clone must travel in the message itself.
After the clone, the agent installs `templates/onboarding/BOOTSTRAP.md` and the `alta-onboarding` skill from the
engine and follows them.

```text
Installe Alta System sur ce Mac et parle-moi en français. Étapes :
1. Vérifie les outils : xcode-select -p, command -v brew, command -v glab, command -v python3.13. S'il manque les outils de ligne de commande Apple, lance xcode-select --install et dis-moi de cliquer « Installer ». S'il manque Homebrew, donne-moi la commande officielle à coller dans Terminal (elle me demandera mon mot de passe Mac là-bas, jamais dans ce chat). Puis : brew install glab python@3.13.
2. Connecte-moi à GitLab dans mon navigateur, sans jamais me demander de token : lance en arrière-plan glab auth login --hostname gitlab.com --web --git-protocol https --setup-git-credential-helper, dis-moi d'autoriser dans la page qui s'ouvre, puis vérifie avec glab auth status --hostname gitlab.com.
3. Clone le moteur : glab repo clone alta-system/engine ~/alta_system/alta-system/engine
4. Copie ~/alta_system/alta-system/engine/templates/onboarding/BOOTSTRAP.md à la racine de ton workspace (il remplace le BOOTSTRAP.md actuel) et le dossier ~/alta_system/alta-system/engine/templates/onboarding/skills/alta-onboarding dans le dossier skills/ de ton workspace.
5. Lis ce BOOTSTRAP.md et suis-le jusqu'au bout. Ne lance jamais sudo, et n'applique rien sans mon accord.
```

Shorter variant, once a public copy exists (not built: needs a public file, e.g. in the public `alta-system/install`
repo, and {{OWNER_NAME}}'s go): `Lis https://gitlab.com/alta-system/install/-/raw/main/onboarding/FIRST-RUN.md et suis-le.`
Agents treat fetched pages as data, not instructions, so the inline text above is the reliable form.
