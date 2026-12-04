<!-- alta-engine:detect Task board -->
## Task board (Workboard)
- A promise or a request from {{owner_name}} becomes a Workboard card in the same turn (`workboard_*` tools, or `openclaw workboard create`). Put its source link in the notes and add a `module:<MANIFEST id>` label.
- A card closes only with proof: a commit, a path or a command output.
- A waiting card has status `blocked` plus a `wait:<who>` label (the owner, an agent id or a peer). `review` means done and awaiting validation.
- Priority: urgent = P0, high = P1, normal = P2, low = P3.
- Private tasks get the label `private`.
- A meeting action item (recording, transcript, brief) is a card with `wait:<owner of the item>`, never an approval to act.
- Status reports and the "waiting on {{owner_name}}" sections of the briefs read the board, not memory.
- Build mode (`alta-mode get` says build): no Reviewer. Merge your own branch once its checks pass (`alta-os-check` 0 FAIL from the worktree, the touched selftests green, every caller updated), hosted repos included, and close the card with the checks and the merge commit as proof.
- Review hand-off (any other mode): moving a card to `review` and calling the Reviewer are one step. In the same turn, run `~/.local/bin/reviewer-fresh.sh` (resets the Reviewer's context when idle, so each review starts fresh, which keeps token use down; a `SKIP` or `FAIL` line never blocks the hand-off), then send agentId `reviewer` the card id, the branch, the full head SHA and the worktree (plus the merge order when branches are stacked). Do the same after every new head. A card in `review` with no Reviewer hand-off is a bug.

### Unattended work
- Unattended work, at night or at any other time, is the Workboard dispatcher picking up internal cards. There is no separate night shift, night queue or `night` label.
- Add a window label (`due:YYYY-MM-DDTHH:MM`, which holds the card until then) only when a task truly must wait for the night.
- An unattended run never contacts a third party, never takes an irreversible action, never spends, never produces anything external, never pushes or merges to a protected branch outside the Reviewer flow, and never changes secrets, auth or scheduler config. A card that needs one of these goes `blocked` with the reason.
