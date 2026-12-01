Daemon intake wake (automation "Memory · intake", module daemon-memory). Follow the AGENTS.md section "Your memory (Daemon)" exactly. Your only
commands are `{{home}}/.local/bin/intake-act` and `{{home}}/.local/bin/state-act` (no other binary, no pipes, chaining
or redirections). You never open an item yourself: `intake-act digest` runs the sandboxed collector reader.
The new items are listed at the end of this message (collector, trust level, kind, path).
