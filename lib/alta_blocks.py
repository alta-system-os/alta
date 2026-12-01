"""alta_blocks: Engine-managed blocks inside an owner-edited Markdown file (main workspace AGENTS.md).

Card 0db1d253, Architect ruling 2026-11-27: a module ships templates/main-workspace/<module>.md; alta-bootstrap writes it
into the main workspace AGENTS.md between two markers and never touches anything outside them:

    <!-- alta-engine:<module> BEGIN ref=<12 hex> -->
    ...rendered template...
    <!-- alta-engine:<module> END -->

An agent's addendum hook (alta-bootstrap step 1 render) uses the same markers with <module> = hook:<point>, e.g.
<!-- alta-engine:hook:charter-addendum BEGIN ref=<12 hex> -->.

ref = the first 12 hex of sha256(rendered body): the same body always gives the same block, so a re-run is a no-op.
Template header (optional first line, stripped from the body): `<!-- alta-engine:detect <heading>[ | <heading>...] -->`
names the headings of an older hand-written section that covers the same rules. Default: the template's own headings.
Such a heading outside every managed block = "unmarked": insert nothing, the owner converts it by hand (NEED).

plan(text, module, body) -> (action, new_text, detail)
  ok        block present, body equal
  append    no block, no unmarked section: block appended at the end (one blank line before it)
  replace   block present, body differs: only the lines between and including the markers change
  unmarked  no block, an unmarked heading exists: new_text is None
  malformed any BEGIN without END or END without BEGIN in the file, or the module's block twice: new_text is None
compare(text, module, template_raw) -> (state, detail), for checks that have no owner values: the template's
  placeholders ({{name}}) match any text on their line. state: ok, drift, missing, unmarked, malformed.
Python 3.9 compatible, stdlib only (task-dispatch.py runs under the system python3).
"""
import hashlib
import re

PLACEHOLDER_RE = re.compile(r"\{\{([A-Za-z_]+)\}\}")
DETECT_RE = re.compile(r"^<!--\s*alta-engine:detect\s+(.+?)\s*-->\s*$")
HEADING_RE = re.compile(r"^#{1,6}\s+(.+?)\s*#*\s*$")
MODULE_RE = re.compile(r"^(hook:)?[a-z0-9][a-z0-9-]*$")   # hook:<point>: an agent addendum (R-053 amendment 2026-11-28)
ANY_BEGIN_RE = re.compile(r"^<!-- alta-engine:((?:hook:)?[a-z0-9-]+) BEGIN ref=(\S+) -->\s*$")
ANY_END_RE = re.compile(r"^<!-- alta-engine:((?:hook:)?[a-z0-9-]+) END -->\s*$")


def begin_line(module, ref):
    return f"<!-- alta-engine:{module} BEGIN ref={ref} -->"


def end_line(module):
    return f"<!-- alta-engine:{module} END -->"


def split_template(raw):
    """(detect_headings, body). body has no detect line, no leading blank lines and ends with exactly one newline."""
    lines = raw.splitlines()
    detect = None
    if lines and DETECT_RE.match(lines[0]):
        detect = [h.strip() for h in DETECT_RE.match(lines[0]).group(1).split("|") if h.strip()]
        lines = lines[1:]
    while lines and not lines[0].strip():
        lines = lines[1:]
    body = "\n".join(lines).rstrip() + "\n"
    if detect is None:
        detect = [HEADING_RE.match(l).group(1) for l in lines if HEADING_RE.match(l)]
    return detect, body


def placeholders(raw):
    return sorted(set(PLACEHOLDER_RE.findall(raw)))


def render(raw, values):
    """(detect, body, missing): body with {{name}} replaced from values; names without a value are listed in missing."""
    detect, body = split_template(raw)
    missing = set()

    def sub(m):
        v = values.get(m.group(1))
        if v is None:
            missing.add(m.group(1))
            return m.group(0)
        return str(v)
    return detect, PLACEHOLDER_RE.sub(sub, body), sorted(missing)


def ref_of(body):
    return hashlib.sha256(body.encode("utf-8")).hexdigest()[:12]


def block_text(module, body):
    return begin_line(module, ref_of(body)) + "\n" + body + end_line(module) + "\n"


def _spans(lines):
    """[(module, begin_idx, end_idx)] of every well-formed block, plus a list of problems."""
    spans, problems, open_ = [], [], None
    for i, l in enumerate(lines):
        b, e = ANY_BEGIN_RE.match(l), ANY_END_RE.match(l)
        if b:
            if open_:
                problems.append(f"line {i + 1}: BEGIN {b.group(1)} inside block {open_[0]}")
            open_ = (b.group(1), i)
        elif e:
            if not open_ or open_[0] != e.group(1):
                problems.append(f"line {i + 1}: END {e.group(1)} without its BEGIN")
            else:
                spans.append((open_[0], open_[1], i))
            open_ = None
    if open_:
        problems.append(f"line {open_[1] + 1}: BEGIN {open_[0]} without END")
    return spans, problems


def find(text, module):
    """('ok', (begin, end)) line indexes, ('missing', None) or ('malformed', detail)."""
    lines = text.splitlines()
    spans, problems = _spans(lines)
    mine = [s for s in spans if s[0] == module]
    if problems:   # any broken marker in the file: never write into it, whatever the module
        return "malformed", "; ".join(problems)
    if len(mine) > 1:
        return "malformed", f"block {module} appears {len(mine)} times"
    if not mine:
        return "missing", None
    return "ok", (mine[0][1], mine[0][2])


def unmarked_heading(text, detect):
    """The first heading line outside every managed block whose title starts with one of detect, else None."""
    lines = text.splitlines()
    spans, _ = _spans(lines)
    inside = set()
    for _, b, e in spans:
        inside.update(range(b, e + 1))
    pats = [re.compile(r"^" + re.escape(h) + r"(\b|\s|$)", re.I) for h in detect or []]
    for i, l in enumerate(lines):
        m = HEADING_RE.match(l)
        if i not in inside and m and any(p.match(m.group(1)) for p in pats):
            return l.strip()
    return None


def body_of(text, span):
    lines = text.splitlines()
    return "\n".join(lines[span[0] + 1:span[1]]).rstrip() + "\n"


def plan(text, module, body, detect):
    if not MODULE_RE.match(module):
        return "malformed", None, f"bad module name {module!r}"
    state, span = find(text, module)
    if state == "malformed":
        return "malformed", None, span
    if state == "ok":
        if body_of(text, span) == body and ANY_BEGIN_RE.match(text.splitlines()[span[0]]).group(2) == ref_of(body):
            return "ok", text, "block current"
        lines = text.splitlines(keepends=True)
        new = "".join(lines[:span[0]]) + block_text(module, body) + "".join(lines[span[1] + 1:])
        return "replace", new, "block differs from the template"
    hit = unmarked_heading(text, detect)
    if hit:
        return "unmarked", None, f"unmarked section {hit!r}: convert it by hand into the managed block"
    base = text if not text or text.endswith("\n") else text + "\n"
    sep = "" if not base or base.endswith("\n\n") else "\n"
    return "append", base + sep + block_text(module, body), "block appended at the end"


def pattern_of(body):
    """Regex for a body whose placeholders match any text on their line."""
    parts = PLACEHOLDER_RE.split(body)
    out = []
    for i, p in enumerate(parts):
        out.append(re.escape(p) if i % 2 == 0 else r"[^\n]+?")
    return re.compile(r"\A" + "".join(out) + r"\Z")


def compare(text, module, template_raw):
    detect, body = split_template(template_raw)
    state, span = find(text, module)
    if state == "malformed":
        return "malformed", span
    if state == "missing":
        hit = unmarked_heading(text, detect)
        return ("unmarked", f"unmarked section {hit!r}: convert it by hand") if hit else ("missing", "no managed block")
    got = body_of(text, span)
    if not pattern_of(body).match(got):
        return "drift", "block differs from the template (hand edit or older Engine)"
    ref = ANY_BEGIN_RE.match(text.splitlines()[span[0]]).group(2)
    if ref != ref_of(got):
        return "drift", f"ref {ref} does not match the block body (edited inside the markers)"
    return "ok", f"block matches the template (ref {ref})"
