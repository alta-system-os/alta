// Node test (node --test): the Reviewer's merge-gate exec argPatterns in agents/reviewer/agent.toml.
// OpenClaw matches argPattern (ECMAScript) against argv without argv[0], joined by single spaces; join() below does the same.
// Card c1e3a431: the gate merges the reviewed commit by its full SHA, never a branch name.
// Card c00758d1: one entry per checkout, -C fixed to {{os_repo}} (OS) or {{engine}} (engine runtime checkout).
// Card 30381a0d (2026-11-29): a third entry, -C fixed to {{workflows}} (alta-system/workflows checkout), plus the
// read-only entries for that checkout (tests/run.sh, agent-precommit.sh --scan-tree).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join as pjoin } from "node:path";
import { fileURLToPath } from "node:url";

const root = pjoin(dirname(fileURLToPath(import.meta.url)), "..");
const toml = readFileSync(pjoin(root, "agent.toml"), "utf8");

const REPO = "/Users/x/alta_system/{{OWNER_SLUG}}-system/{{OWNER_OS_REPO}}";
const ENGINE = "/Users/x/alta_system/alta-system/os";
const WORKFLOWS = "/Users/x/alta_system/alta-system/workflows";
// alta-bootstrap fills {{os_repo}}, {{engine}} and {{workflows}} with absolute paths before the entries reach the approvals store
const render = (l) => l.replaceAll("{{os_repo}}", REPO).replaceAll("{{engine}}", ENGINE).replaceAll("{{workflows}}", WORKFLOWS);
const lines = toml.split("\n").filter((l) => /^argPattern = '''.*merge --no-ff/.test(l));
assert.equal(lines.length, 3, "exactly three merge-gate argPattern lines (OS checkout, engine checkout, workflows checkout)");
const gate = (placeholder) => {
  const l = lines.filter((x) => x.startsWith(`argPattern = '''^-C ${placeholder} (`));
  assert.equal(l.length, 1, `one merge-gate line with -C ${placeholder}`);
  return new RegExp(render(l[0]).match(/^argPattern = '''(.*)'''\s*$/)[1]);
};
const osRe = gate("{{os_repo}}");
const engineRe = gate("{{engine}}");
const workflowsRe = gate("{{workflows}}");
// the three entries differ only by the -C value
const norm = (l) => l.replace(/^(argPattern = '''\^-C )\{\{(os_repo|engine|workflows)\}\} /, "$1X ");
for (const l of lines) assert.notEqual(norm(l), l, "each merge-gate line names one placeholder checkout");
assert.equal(norm(lines[0]), norm(lines[1]), "OS and engine entries have the same form");
assert.equal(norm(lines[0]), norm(lines[2]), "OS and workflows entries have the same form");
assert.equal(norm(lines[1]), norm(lines[2]), "engine and workflows entries have the same form");
// the store allows a command when any entry matches
const both = (s) => osRe.test(s) || engineRe.test(s) || workflowsRe.test(s);

const SHA = "0123456789abcdef0123456789abcdef01234567";
const OTHER = "fedcba9876543210fedcba9876543210fedcba98";
const BR = "build/2026-11-25-reviewer-gate-sha";
const msg = (sha = SHA, br = BR, text = "merge gate by SHA") => `Merge branch '${br}' (${text}; reviewed by Reviewer at ${sha})`;
const argv = (...a) => a.join(" ");

function suite(name, re, REPO) {
  const merge = (target = SHA, m1 = msg(), m2 = "Agent: reviewer") => argv("-C", REPO, "merge", "--no-ff", target, "-m", m1, "-m", m2);

  test(`${name}: SHA merge with the fixed message and trailer is allowed`, () => {
    assert.match(merge(), re);
    for (const t of ["maint", "dissolve", "arch", "mirror", "fleet"]) assert.match(merge(SHA, msg(SHA, `${t}/2026-11-25-x-1`)), re);
  });

  test(`${name}: merge --abort and revert of a merge stay allowed`, () => {
    assert.match(argv("-C", REPO, "merge", "--abort"), re);
    assert.match(argv("-C", REPO, "revert", "--no-edit", "-m", "1", "557a909"), re);
    assert.match(argv("-C", REPO, "revert", "--no-edit", "-m", "1", SHA), re);
  });

  test(`${name}: branch-name merge target is denied`, () => {
    assert.doesNotMatch(merge(BR), re);
    assert.doesNotMatch(merge("main"), re);
    assert.doesNotMatch(merge("HEAD"), re);
  });

  test(`${name}: short or over-long SHA as target is denied`, () => {
    assert.doesNotMatch(merge(SHA.slice(0, 7), msg(SHA.slice(0, 7))), re);
    assert.doesNotMatch(merge(SHA.slice(0, 39), msg(SHA.slice(0, 39))), re);
    assert.doesNotMatch(merge(SHA + "0", msg(SHA + "0")), re);
    assert.doesNotMatch(merge(SHA.toUpperCase(), msg(SHA.toUpperCase())), re);
  });

  test(`${name}: message must name the same SHA as the merge target`, () => {
    assert.doesNotMatch(merge(SHA, msg(OTHER)), re);
    assert.doesNotMatch(merge(SHA, msg(SHA.slice(0, 7))), re);
  });

  test(`${name}: -X theirs, a strategy or a second ref is denied`, () => {
    const base = ["-C", REPO, "merge", "--no-ff"];
    assert.doesNotMatch(argv(...base, "-X", "theirs", SHA, "-m", msg(), "-m", "Agent: reviewer"), re);
    assert.doesNotMatch(argv(...base, SHA, "-X", "theirs", "-m", msg(), "-m", "Agent: reviewer"), re);
    assert.doesNotMatch(argv(...base, SHA, "-m", msg(), "-m", "Agent: reviewer", "-X", "theirs"), re);
    assert.doesNotMatch(argv(...base, SHA, OTHER, "-m", msg(), "-m", "Agent: reviewer"), re);
    assert.doesNotMatch(argv(...base, SHA, "main", "-m", msg(), "-m", "Agent: reviewer"), re);
    assert.doesNotMatch(argv(...base, SHA, "-m", msg(), "-m", "Agent: reviewer", OTHER), re);
    assert.doesNotMatch(argv(...base, "-s", "ours", SHA, "-m", msg(), "-m", "Agent: reviewer"), re);
    assert.doesNotMatch(argv("-C", REPO, "merge", "--ff-only", SHA, "-m", msg(), "-m", "Agent: reviewer"), re);
    assert.doesNotMatch(argv("-C", REPO, "merge", "--no-ff", "--no-verify", SHA, "-m", msg(), "-m", "Agent: reviewer"), re);
    // options or a ref smuggled inside the free text of the first -m (argv boundaries vanish in the join)
    assert.doesNotMatch(merge(SHA, msg(SHA, BR, "x -X theirs")), re);
    assert.doesNotMatch(merge(SHA, msg(SHA, BR, `x) -X theirs -m Merge branch '${BR}' (y`)), re);
    assert.doesNotMatch(argv(...base, SHA, "-m", `Merge branch '${BR}' (x`, "-X", "theirs", "-m", `y; reviewed by Reviewer at ${SHA})`, "-m", "Agent: reviewer"), re);
    assert.doesNotMatch(argv(...base, SHA, "-m", `Merge branch '${BR}' (x`, "-m", `y; reviewed by Reviewer at ${SHA})`, "-m", "Agent: reviewer"), re);
  });

  test(`${name}: missing or altered Agent trailer is denied`, () => {
    assert.doesNotMatch(argv("-C", REPO, "merge", "--no-ff", SHA, "-m", msg()), re);
    assert.doesNotMatch(merge(SHA, msg(), "Agent: main"), re);
    assert.doesNotMatch(merge(SHA, msg(), "Agent: reviewer extra"), re);
    assert.doesNotMatch(merge(SHA, msg(), "agent: reviewer"), re);
  });

  test(`${name}: first -m outside the fixed form is denied`, () => {
    assert.doesNotMatch(merge(SHA, `Merge ${SHA}`), re);
    assert.doesNotMatch(merge(SHA, msg(SHA, "feature/2026-11-25-x")), re);
    assert.doesNotMatch(merge(SHA, `Merge branch '${BR}' (; reviewed by Reviewer at ${SHA})`), re);
    assert.doesNotMatch(merge(SHA, `Merge branch '${BR}' (text, reviewed by Reviewer at ${SHA})`), re);
  });

  test(`${name}: other git verbs are denied (push, fetch, reset, checkout, commit, tag, merge into a branch)`, () => {
    for (const rest of [["push"], ["push", "origin", "main"], ["push", "--tags"], ["fetch"], ["pull"], ["reset", "--hard", SHA],
      ["checkout", SHA], ["commit", "-m", "x"], ["tag", "v1"], ["rebase", SHA], ["cherry-pick", SHA], ["revert", SHA],
      ["revert", "--no-edit", SHA], ["merge", SHA, "-m", msg(), "-m", "Agent: reviewer"]])
      assert.doesNotMatch(argv("-C", REPO, ...rest), re);
    assert.doesNotMatch(argv("-C", REPO, "merge", "--abort", "&&", "push"), re);
    assert.doesNotMatch(argv("-C", REPO, "merge", "--no-ff", SHA, "-m", msg(), "-m", "Agent: reviewer", "push"), re);
  });
}

suite("OS checkout", osRe, REPO);
suite("engine checkout", engineRe, ENGINE);
suite("workflows checkout", workflowsRe, WORKFLOWS);

const ok = (repo) => argv("-C", repo, "merge", "--no-ff", SHA, "-m", msg(), "-m", "Agent: reviewer");

test("each entry is bound to its own checkout (merge, abort and revert never cross checkouts)", () => {
  const gates = [["OS", REPO, osRe], ["engine", ENGINE, engineRe], ["workflows", WORKFLOWS, workflowsRe]];
  for (const [name, , re] of gates)
    for (const [oname, orepo, ore] of gates)
      for (const cmd of [ok(orepo), argv("-C", orepo, "merge", "--abort"), argv("-C", orepo, "revert", "--no-edit", "-m", "1", SHA)])
        assert.equal(re.test(cmd), re === ore, `${oname} command vs ${name} entry: ${cmd.slice(0, 70)}`);
});

test("any other cwd is denied by every merge-gate entry (worktree, engine subfolder, prefix, sibling, relative, tilde, no -C)", () => {
  for (const repo of [
    "/Users/x/.local/share/worktrees/{{OWNER_OS_REPO}}/some-branch",
    "/Users/x/.local/share/worktrees/engine/some-branch",
    `${ENGINE}/tools`, `${ENGINE}-old`, `${ENGINE}/`, `${ENGINE}/..`, `${REPO}/..`, `${REPO}x`,
    "/Users/x/alta_system/alta-system/install", "/tmp/engine", "engine", ".", "~/alta_system/alta-system/os",
    `/Users/x/alta_system/alta-system/os ${ENGINE}`, `${ENGINE} -C /tmp/evil`,
    "/Users/x/.local/share/worktrees/workflows-packages", "/Users/x/.local/share/worktrees/workflows/remarkable-v020",
    `${WORKFLOWS}/briefing`, `${WORKFLOWS}-old`, `${WORKFLOWS}/`, `${WORKFLOWS}/..`, "workflows", "~/alta_system/alta-system/workflows",
    `${WORKFLOWS} -C /tmp/evil`, `${WORKFLOWS} ${REPO}`, `${REPO} ${WORKFLOWS}`,
  ]) {
    assert.ok(!both(ok(repo)), `merge denied in ${repo}`);
    assert.ok(!both(argv("-C", repo, "merge", "--abort")), `abort denied in ${repo}`);
    assert.ok(!both(argv("-C", repo, "revert", "--no-edit", "-m", "1", SHA)), `revert denied in ${repo}`);
  }
  assert.ok(!both(argv("merge", "--no-ff", SHA, "-m", msg(), "-m", "Agent: reviewer")), "no -C denied");
  assert.ok(!both(argv("-C", ENGINE, "-C", "/tmp/evil", "merge", "--no-ff", SHA, "-m", msg(), "-m", "Agent: reviewer")), "second -C denied");
  assert.ok(!both(argv("-c", "core.hooksPath=/tmp", "-C", ENGINE, "merge", "--abort")), "-c config before -C denied");
  assert.ok(!both(argv("-C", WORKFLOWS, "-C", "/tmp/evil", "merge", "--no-ff", SHA, "-m", msg(), "-m", "Agent: reviewer")), "second -C after workflows denied");
});

test("a push in the engine checkout is denied by every merge-gate entry", () => {
  for (const r of ["push", "push origin main", "push origin --tags", "push --force origin main"]) {
    assert.ok(!both(`-C ${ENGINE} ${r}`), r);
    assert.ok(!both(`-C ${REPO} ${r}`), r);
    assert.ok(!both(`-C ${WORKFLOWS} ${r}`), r);
  }
});

// ---- workflows checkout: cases the shared suite does not spell out
test("workflows: -c config before (or after) -C, chained commands and shell syntax are denied", () => {
  const m = ok(WORKFLOWS);
  assert.match(m, workflowsRe);
  for (const c of [
    argv("-c", "core.hooksPath=/tmp", "-C", WORKFLOWS, "merge", "--abort"),
    argv("-c", "core.hooksPath=/tmp", "-C", WORKFLOWS, "merge", "--no-ff", SHA, "-m", msg(), "-m", "Agent: reviewer"),
    argv("-C", WORKFLOWS, "-c", "core.hooksPath=/tmp", "merge", "--abort"),
    `${m} && /usr/bin/git -C ${WORKFLOWS} push`, `${m}; push`, `${m} | sh`, `${m}\npush`,
    argv("-C", WORKFLOWS, "merge", "--abort", "&&", "push"), argv("-C", WORKFLOWS, "merge", "--abort;", "push"),
    argv("-C", WORKFLOWS, "merge", "--abort", "push"), argv("-C", WORKFLOWS, "revert", "--no-edit", "-m", "1", SHA, "&&", "push"),
    argv("-C", WORKFLOWS, "revert", "--no-edit", "-m", "1", `${SHA.slice(0, 8)};id`),
  ]) assert.ok(!both(c), c);
});

test("workflows: branch-name targets are denied, including the live workflows branches", () => {
  for (const t of ["build/2026-11-29-workflows-packages", "build/2026-11-29-workflows-v1", "origin/main", "main", "HEAD", "FETCH_HEAD"])
    assert.ok(!both(argv("-C", WORKFLOWS, "merge", "--no-ff", t, "-m", msg(SHA, BR), "-m", "Agent: reviewer")), t);
});

// ---- read-only entries for the workflows checkout (tests/run.sh, agent-precommit.sh --scan-tree)
const unquote = (v) => (v.startsWith("'''") ? v.slice(3, -3) : v.slice(1, -1));
const entries = toml.split("[[tools.exec.allow]]").slice(1).map((b) => {
  const pick = (k) => {
    const m = b.match(new RegExp(`^${k} = ('''.*'''|'[^']*'|"[^"]*")`, "m"));
    return m ? render(unquote(m[1])) : null;
  };
  return { pattern: pick("pattern"), argPattern: pick("argPattern") };
});

test("workflows tests/run.sh: exact path, no arguments only", () => {
  const e = entries.filter((x) => x.pattern === `${WORKFLOWS}/tests/run.sh`);
  assert.equal(e.length, 1);
  const re = new RegExp(e[0].argPattern);
  assert.match("", re);
  for (const a of ["x", "--help", " ", "; push", "&& rm -rf /", "$(id)", "`id`", "| sh", "\nid", "-c id"]) assert.doesNotMatch(a, re, a);
  assert.ok(!entries.some((x) => x.pattern && x.pattern.startsWith(WORKFLOWS) && x.pattern.includes("*")), "no glob under {{workflows}}");
});

test("workflows privacy scan: --scan-tree fixed to the checkout, link and resolved path only", () => {
  const e = entries.filter((x) => x.pattern && x.pattern.endsWith("/agent-precommit.sh"));
  // resolved path: {{os_repo}} in the OS repo template, {{engine}} once alta-engine-stage rewrites agents/ (Engine copy)
  const got = e.map((x) => x.pattern).sort();
  assert.ok([REPO, ENGINE].some((r) => JSON.stringify(got) === JSON.stringify([`${r}/scripts/checks/agent-precommit.sh`, "~/.local/bin/agent-precommit.sh"])), JSON.stringify(got));
  for (const { argPattern } of e) {
    const re = new RegExp(argPattern);
    assert.match(`--scan-tree ${WORKFLOWS}`, re);
    for (const a of ["", "--scan-tree", `--scan-tree ${REPO}`, `--scan-tree ${ENGINE}`, `--scan-tree ${WORKFLOWS}/`, `--scan-tree ${WORKFLOWS}/..`,
      `--scan-tree ${WORKFLOWS}-old`, `--scan-tree ${WORKFLOWS} x`, `--scan-tree ${WORKFLOWS}; push`, `--scan-tree ${WORKFLOWS} && id`,
      `--scan-tree ${WORKFLOWS}\nid`, "--scan-tree /tmp", "--scan-text", "--pre-push origin x", `--pre-push ${WORKFLOWS}`,
      `x --scan-tree ${WORKFLOWS}`, "--scan-tree ~/alta_system/alta-system/workflows", `--scan-tree $(id)`])
      assert.doesNotMatch(a, re, a);
  }
});

test("no git grep in any git entry (git grep -O runs a command)", () => {
  const git = entries.filter((x) => x.pattern === "/usr/bin/git");
  for (const { argPattern } of git) assert.ok(!/\bgrep\b/.test(argPattern.replace(/# .*$/, "")), argPattern);
  const ro = new RegExp(git.find((x) => x.argPattern.includes("status")).argPattern);
  assert.doesNotMatch(`-C ${WORKFLOWS} grep -Ox foo`, ro);
  assert.ok(!git.some((x) => new RegExp(x.argPattern).test(`-C ${WORKFLOWS} grep -Ox foo`)), "git grep denied in workflows");
  assert.match(`-C ${WORKFLOWS} status`, ro);
});

test("typed branches: fix/, docs/ and chore/ merge like build/ (2026-12-04, PR #6 could not pass the gate)", () => {
  for (const re of [osRe, engineRe, workflowsRe])
    for (const b of ["fix/2026-12-04-intake-act-python311", "docs/2026-12-04-readme-launch", "chore/2026-12-03-launch-cleanup", "maint/2026-12-04-x"])
      assert.match(argv("-C", re === osRe ? REPO : re === engineRe ? ENGINE : WORKFLOWS, "merge", "--no-ff", SHA, "-m",
        `Merge branch '${b}' (one line; reviewed by Reviewer at ${SHA})`, "-m", "Agent: reviewer"), re, b);
  for (const b of ["feature/2026-12-04-x", "fix/x", "hotfix/2026-12-04-x", "fix/2026-12-04-X"])
    assert.doesNotMatch(argv("-C", REPO, "merge", "--no-ff", SHA, "-m", `Merge branch '${b}' (one line; reviewed by Reviewer at ${SHA})`,
      "-m", "Agent: reviewer"), osRe, b);
});

test("Python repo tests in a worktree: exact path, no arguments", () => {
  const e = entries.filter((x) => x.pattern === "~/.local/share/worktrees/**/tests/*.py");
  assert.equal(e.length, 1);
  const re = new RegExp(e[0].argPattern);
  assert.match("", re);
  for (const a of ["x", "-c id", "; id", "$(id)", "--help"]) assert.doesNotMatch(a, re, a);
});

test("alta-mode get: link and resolved path, `get` only (2026-12-04, every wake started with a denied exec)", () => {
  const e = entries.filter((x) => x.pattern && x.pattern.endsWith("/alta-mode"));
  assert.equal(e.length, 2);
  for (const { argPattern } of e) {
    const re = new RegExp(argPattern);
    assert.match("get", re);
    for (const a of ["", "set build", "set rest", "get x", "get; id", "--help", "get\nset rest"]) assert.doesNotMatch(a, re, a);
  }
});
