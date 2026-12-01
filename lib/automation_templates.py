"""Automation templates of the Engine (card 0db1d253): one definition of where they live and of their identity.

Read by scripts/checks/alta-os-check and scripts/checks/depmap.py (alta-bootstrap has its own copy of the rule, it runs
on Python 3.11+ only and from the engine checkout). Stdlib only, Python 3.9 safe, no writes.

Template roots (same format: <slug>.json + optional @<slug>.message.md / @<slug>.trigger.js):
  templates/automations/<module>/<slug>.json      module-owned job      key alta:<module>:<slug>
  templates/agents/<id>/automation/<slug>.json    core agent (OS repo)  key alta:agent-<id>:<slug>
  agents/<id>/automation/<slug>.json              core agent (stage)    key alta:agent-<id>:<slug>
"""
import glob
import json
import os
import re

ROOTS = (("templates", "automations", "*", "*.json"), ("templates", "agents", "*", "automation", "*.json"),
         ("agents", "*", "automation", "*.json"))


def template_paths(root):
    """Sorted repo-relative paths of every automation template under root."""
    out = set()
    for parts in ROOTS:
        for p in glob.glob(os.path.join(root, *parts)):
            out.add(os.path.relpath(p, root))
    return sorted(out)


def template_key(rel):
    """alta:<module>:<slug> for a template path, or None when the path is not a template."""
    parts = rel.split("/")
    slug = parts[-1][:-5] if parts[-1].endswith(".json") else None
    if not slug:
        return None
    if len(parts) == 4 and parts[:2] == ["templates", "automations"]:
        return f"alta:{parts[2]}:{slug}"
    if len(parts) == 5 and parts[:2] == ["templates", "agents"] and parts[3] == "automation":
        return f"alta:agent-{parts[2]}:{slug}"
    if len(parts) == 4 and parts[0] == "agents" and parts[2] == "automation":
        return f"alta:agent-{parts[1]}:{slug}"
    return None


def load(root, rel):
    """(spec, text, refs): the JSON spec (placeholders left as they are), the message and trigger text joined, and the
    repo-relative paths of its @files. Raises ValueError on an unreadable spec or a missing @file."""
    p = os.path.join(root, rel)
    try:
        spec = json.load(open(p, encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ValueError(f"{rel} unreadable: {e}")
    refs, texts = [], []
    for ref in ((spec.get("payload") or {}).get("message"), (spec.get("trigger") or {}).get("script")):
        if isinstance(ref, str) and ref.startswith("@"):
            r = os.path.join(os.path.dirname(rel), ref[1:])
            refs.append(r)
            try:
                texts.append(open(os.path.join(root, r), encoding="utf-8").read())
            except OSError:
                raise ValueError(f"{rel}: {ref} missing")
        elif isinstance(ref, str):
            texts.append(ref)
    return spec, "\n".join(texts), refs


PLACEHOLDER_HOME = re.compile(r"\{\{home\}\}")


def as_home_paths(text):
    """Template text with {{home}} as ~, so the usual path checks can read it."""
    return PLACEHOLDER_HOME.sub("~", text or "")
