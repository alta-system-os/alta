#!/usr/bin/env -S /usr/bin/python3 -I
"""Contract test of the `deliver` backends, version 1 (DELIVER.md): put and pull of every backend that declares
`[provides] deliver = 1` in its module.toml, on fixtures. The remarkable package clone is looked up in
$ALTA_PACKAGES (default ~/alta_system/alta-system/packages), the briefing workflow next to this one
(<workflows checkout>/briefing); a missing one is a SKIP. No network, no device: a temp HOME with a fake
rmapi and a fake rmc for the reMarkable, a temp iCloud Drive root and a fake brctl for the iPad. Also checks the
optional BRIEFING_DELIVERY_TARGET hook of briefing-render.sh (briefing workflow) (default path unchanged) when Chrome is
installed. Needs ~/.local/share/rmc-venv/bin/python (pymupdf) for the fixtures and the page diff; without it those
cases are skipped with a SKIP line. Run: /usr/bin/python3 -I tests/test_deliver_contract.py [--no-render] (--no-render skips the Chrome cases; the
MANIFEST check of module ipad uses it). Exit 0 = all passed."""
import json, os, shutil, stat, subprocess, sys, tempfile, zipfile

REPO = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
REAL_HOME = os.path.expanduser("~")
VENV_PY = os.path.join(REAL_HOME, ".local/share/rmc-venv/bin/python")
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PKGS = os.path.expanduser(os.environ.get("ALTA_PACKAGES") or "~/alta_system/alta-system/packages")
CHECKOUT = os.path.dirname(REPO)   # <workflows checkout>/ipad
MOD = lambda m: REPO if m == "ipad" else os.path.join(os.path.dirname(REPO) if m == "briefing" else PKGS, m)
RM = os.path.join(MOD("remarkable"), "rm-deliver")
IPAD = os.path.join(REPO, "ipad-deliver")
RENDER = os.path.join(MOD("briefing"), "briefing-render.sh")
results, skips = [], []


def t(name, cond, detail=""):
    results.append(bool(cond))
    print(("OK   " if cond else "FAIL ") + name + ("" if cond or not detail else f"  [{detail}]"), flush=True)


def skip(name, why):
    skips.append(name)
    print(f"SKIP {name} ({why})", flush=True)


def run(cmd, env, cwd=None, timeout=120):
    p = subprocess.run(cmd, capture_output=True, text=True, env=env, cwd=cwd, timeout=timeout)
    return p.returncode, p.stdout.strip(), p.stderr.strip()


def have_venv():
    return os.access(VENV_PY, os.X_OK) and subprocess.run([VENV_PY, "-I", "-c", "import pymupdf"],
                                                          capture_output=True).returncode == 0


def venv(code, *args):
    subprocess.run([VENV_PY, "-I", "-c", code] + list(args), check=True, capture_output=True)


MAKE_PDF = r'''
import sys, pymupdf
d = pymupdf.open()
for i in range(2):
    p = d.new_page(width=420, height=595)
    p.insert_text((40, 60), f"Brief page {i + 1}", fontsize=14)
d.save(sys.argv[1])
'''
INK = r'''
import sys, pymupdf
d = pymupdf.open(sys.argv[1]); p = d[int(sys.argv[2])]
s = p.new_shape(); s.draw_line((60, 200), (300, 260)); s.draw_line((60, 260), (300, 200))
s.finish(color=(0, 0, 0), width=3); s.commit()
d.save(sys.argv[3])
'''
RESAVE = r'''
import sys, pymupdf
d = pymupdf.open(sys.argv[1]); d.set_metadata({"title": "re-saved on the iPad"}); d.save(sys.argv[2])
'''
MINIMAL_PDF = (b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
               b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 420 595]>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n")

FAKE_RMAPI = r'''#!/usr/bin/python3 -I
# Fake rmapi (contract test): JSON state next to the script, never the network.
import json, os, shutil, sys, zipfile
here = os.path.dirname(os.path.abspath(__file__))
sp = os.path.join(here, "rmapi-state.json")
st = json.load(open(sp))
open(os.path.join(here, "rmapi-calls.log"), "a").write(json.dumps(sys.argv[1:]) + "\n")
cmd, a = sys.argv[1], sys.argv[2:]
if cmd == "ls":
    if a[0] not in st["folders"]:
        sys.stderr.write("Error: no matches for '" + a[0] + "'\n"); sys.exit(1)
    for n in st["folders"][a[0]]:
        print("[f]\t" + n)
elif cmd == "put":
    if "--force" in a:
        sys.exit(3)
    src, folder = a[0], a[1]; name = os.path.splitext(os.path.basename(src))[0]
    if folder not in st["folders"] or name in st["folders"][folder]:
        sys.stderr.write("entry already exists\n"); sys.exit(1)
    st["folders"][folder].append(name)
    keep = os.path.join(here, "docs"); os.makedirs(keep, exist_ok=True)
    shutil.copyfile(src, os.path.join(keep, folder.strip("/").replace("/", "_") + "__" + name + ".pdf"))
    json.dump(st, open(sp, "w"))
elif cmd == "stat":
    folder, name = a[0].rsplit("/", 1)
    if name in st["folders"].get(folder or "/", []):
        print(json.dumps({"ID": "fake-" + name}))
    else:
        sys.exit(1)
elif cmd == "get":
    folder, name = a[0].rsplit("/", 1)
    if name not in st["folders"].get(folder or "/", []):
        sys.stderr.write("Error: no matches for '" + name + "'\n"); sys.exit(1)
    pdf = os.path.join(here, "docs", folder.strip("/").replace("/", "_") + "__" + name + ".pdf")
    uid = "u1"
    with zipfile.ZipFile(os.path.join(os.getcwd(), name + ".rmdoc"), "w") as z:
        z.writestr(uid + ".content", json.dumps({"cPages": {"pages": [{"id": "p1"}, {"id": "p2"}]}}))
        if os.path.exists(pdf):
            z.write(pdf, uid + ".pdf")
        if a[0] in st.get("inked", []):
            z.writestr(uid + "/p2.rm", "fake strokes")
else:
    sys.exit(2)
'''
FAKE_RMC = r'''#!/bin/sh
# Fake rmc (contract test): any .rm becomes one SVG stroke. rmc -t svg -o <out.svg> <in.rm>
out="$4"
printf '%s' '<svg xmlns="http://www.w3.org/2000/svg" width="420" height="595"><line x1="40" y1="300" x2="380" y2="340" stroke="black" stroke-width="4"/></svg>' > "$out"
'''
FAKE_CHROME_NOTE = "renders with the real headless Chrome (offline file:// page)"


def write_exec(path, body):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(body)
    os.chmod(path, 0o700)


def test_declarations():
    # the Engine lib (TOML reader): $ALTA_ENGINE, else `engine` in ~/.config/alta/system.toml; none = SKIP
    engine = os.environ.get("ALTA_ENGINE", "")
    if not engine:
        try:
            for line in open(os.path.join(REAL_HOME, ".config/alta/system.toml")):
                if line.startswith("engine") and '"' in line:
                    engine = line.split('"')[1]
                    break
        except OSError:
            pass
    lib = os.path.join(os.path.expanduser(engine), "lib")
    if not engine or not os.path.isfile(os.path.join(lib, "alta_hooks.py")):
        skip("module.toml declarations", "no Engine lib (set ALTA_ENGINE)")
        return
    sys.path.insert(0, lib)
    import alta_hooks
    for mod, script in (("remarkable", "rm-deliver"), ("ipad", "ipad-deliver")):
        if not os.path.isfile(os.path.join(MOD(mod), "module.toml")):
            skip(f"{mod}: declarations", f"no module at {MOD(mod)}"); continue
        m = alta_hooks.load_toml(os.path.join(MOD(mod), "module.toml"))
        t(f"{mod}: module.toml [provides] deliver = 1", (m.get("provides") or {}).get("deliver") == 1)
        t(f"{mod}: [files] deliver names an executable", (m.get("files") or {}).get("deliver") == script
          and os.access(os.path.join(MOD(mod), script), os.X_OK))
    if not os.path.isfile(os.path.join(MOD("briefing"), "module.toml")):
        skip("briefing: delivery_target param", f"no workflow at {MOD('briefing')}"); return
    b = alta_hooks.load_toml(os.path.join(MOD("briefing"), "module.toml"))
    t("briefing: param delivery_target defaults to remarkable",
      ((b.get("params") or {}).get("delivery_target") or {}).get("default") == "remarkable")


def test_remarkable(tmp, pdf, venv_ok):
    home = os.path.join(tmp, "rm-home")
    rmbin = os.path.join(home, ".local/bin")
    write_exec(os.path.join(rmbin, "rmapi"), FAKE_RMAPI)
    with open(os.path.join(rmbin, "rmapi-state.json"), "w") as f:
        json.dump({"folders": {"/Alta": ["Already there"], "/Other": []}, "inked": []}, f)
    # config: ~/.config/remarkable/config.json (package remarkable >= 0.2); the 0.1 path too, for an older clone
    for cfg in (os.path.join(home, ".config/remarkable/config.json"), os.path.join(home, ".config/alta/remarkable.json")):
        os.makedirs(os.path.dirname(cfg), exist_ok=True)
        with open(cfg, "w") as f:
            json.dump({"folders": {"alta": "/Alta"}, "default": "alta"}, f)
        os.chmod(cfg, 0o600)
    env = {"HOME": home, "PATH": "/usr/bin:/bin", "RM_RMC_PYTHON": VENV_PY, "ALTA_RMC_PYTHON": VENV_PY}
    calls = lambda: [json.loads(l) for l in open(os.path.join(rmbin, "rmapi-calls.log"))] \
        if os.path.exists(os.path.join(rmbin, "rmapi-calls.log")) else []

    rc, o, e = run([RM, "put", pdf, "/Alta", "Brief 1"], env)
    t("rm put: prints the delivered path, exit 0", rc == 0 and o == "/Alta/Brief 1", f"{rc} {o!r} {e!r}")
    t("rm put: never --force", not any("--force" in c for c in calls()))
    rc, o, e = run([RM, "put", pdf, "alta", "Brief 2"], env)
    t("rm put: an alias resolves to its folder path", rc == 0 and o == "/Alta/Brief 2", f"{rc} {o!r}")
    rc, o, e = run([RM, "put", pdf, "/Alta", "Already there"], env)
    t("rm put: existing name -> UPLOADFAIL, exit 0", rc == 0 and o.startswith("UPLOADFAIL ") and "exists" in o, o)
    rc, o, e = run([RM, "put", pdf, "/Other", "Brief 3"], env)
    t("rm put: folder off the allowlist -> UPLOADFAIL", rc == 0 and o.startswith("UPLOADFAIL ") and "allowlist" in o, o)
    t("rm put: nothing uploaded to /Other", json.load(open(os.path.join(rmbin, "rmapi-state.json")))["folders"]["/Other"] == [])
    rc, o, e = run([RM, "put", pdf, "/Alta", "a/b"], env)
    t("rm put: bad title -> UPLOADFAIL bad-title", rc == 0 and o == "UPLOADFAIL bad-title", o)
    rc, o, e = run([RM, "put", os.path.join(tmp, "missing.pdf"), "/Alta", "X"], env)
    t("rm put: missing file -> UPLOADFAIL no-file", rc == 0 and o == "UPLOADFAIL no-file", o)
    led = os.path.join(home, ".local/share/remarkable/sent.jsonl")
    lines = [json.loads(l) for l in open(led)] if os.path.exists(led) else []
    t("rm put: rm-send ledger records requester deliver", any(l.get("requester") == "deliver" and l.get("result") == "sent"
                                                             for l in lines))
    rc, o, e = run([RM, "put", pdf, "/Alta"], env)
    t("rm: usage error -> exit 2, no marker", rc == 2 and o == "", f"{rc} {o!r}")

    if not venv_ok:
        skip("rm pull", f"no pymupdf venv at {VENV_PY}")
        return
    write_exec(os.path.join(home, ".local/share/rmc-venv/bin/rmc"), FAKE_RMC)
    out = os.path.join(tmp, "rm-out")
    rc, o, e = run([RM, "pull", "/Alta", "Not uploaded", out], env)
    t("rm pull: unknown document -> NOTSYNCED, exit 0, reason on stderr", rc == 0 and o == "NOTSYNCED" and e, f"{rc} {o!r}")
    rc, o, e = run([RM, "pull", "/Alta", "Brief 1", out], env)
    t("rm pull: no strokes -> NONE", rc == 0 and o == "NONE", f"{rc} {o!r} {e[-200:]!r}")
    st = json.load(open(os.path.join(rmbin, "rmapi-state.json")))
    st["inked"] = ["/Alta/Brief 1"]
    json.dump(st, open(os.path.join(rmbin, "rmapi-state.json"), "w"))
    rc, o, e = run([RM, "pull", "alta", "Brief 1", out], env)
    t("rm pull: strokes on page 2 -> ANNOTATED 1", rc == 0 and o == "ANNOTATED 1", f"{rc} {o!r} {e[-300:]!r}")
    t("rm pull: annotated.pdf and page-2.png written", os.path.isfile(os.path.join(out, "annotated.pdf"))
      and os.path.isfile(os.path.join(out, "page-2.png")))


def test_ipad(tmp, pdf, venv_ok):
    root, state = os.path.join(tmp, "icloud"), os.path.join(tmp, "ipad-state")
    fake_brctl = os.path.join(tmp, "fakebin/brctl")
    write_exec(fake_brctl, "#!/bin/sh\necho \"$@\" >> \"$(dirname \"$0\")/brctl.log\"\nexit 0\n")
    env = {"HOME": os.path.join(tmp, "ipad-home"), "PATH": "/usr/bin:/bin", "ALTA_IPAD_ROOT": root,
           "ALTA_IPAD_STATE": state, "ALTA_IPAD_BRCTL": fake_brctl, "ALTA_RMC_PYTHON": VENV_PY,
           "ALTA_IPAD_PULL_TIMEOUT": "1"}
    os.makedirs(env["HOME"])
    rc, o, e = run([IPAD, "put", pdf, "Alta", "Brief"], env)
    t("ipad put: no iCloud Drive -> UPLOADFAIL no-icloud, exit 0", rc == 0 and o == "UPLOADFAIL no-icloud", o)
    rc, o, e = run([IPAD, "check"], env)
    t("ipad check: read-only, exit 0, writes nothing", rc == 0 and not os.path.exists(root) and not os.path.exists(state), o)
    os.makedirs(root)
    dest = os.path.join(root, "Alta", "Brief.pdf")
    rc, o, e = run([IPAD, "put", pdf, "/Alta", "Brief"], env)
    t("ipad put: prints the delivered path", rc == 0 and o == dest, f"{rc} {o!r} {e!r}")
    t("ipad put: same bytes as the source", os.path.isfile(dest) and open(dest, "rb").read() == open(pdf, "rb").read())
    t("ipad put: no temp file left", sorted(os.listdir(os.path.join(root, "Alta"))) == ["Brief.pdf"],
      os.listdir(os.path.join(root, "Alta")))
    t("ipad put: original kept for the pull", os.path.isfile(os.path.join(state, "Alta", "Brief.pdf")))
    with open(dest, "ab") as f:
        f.write(b"%handwriting")
    rc, o, e = run([IPAD, "put", pdf, "Alta", "Brief"], env)
    t("ipad put: existing name -> UPLOADFAIL exists, file untouched",
      rc == 0 and o == "UPLOADFAIL exists" and open(dest, "rb").read().endswith(b"%handwriting"), o)
    with open(dest, "wb") as f:
        f.write(open(pdf, "rb").read())
    open(os.path.join(root, "Alta", ".Evicted.pdf.icloud"), "w").close()
    rc, o, e = run([IPAD, "put", pdf, "Alta", "Evicted"], env)
    t("ipad put: an evicted iCloud copy counts as existing", rc == 0 and o == "UPLOADFAIL exists", o)
    for args, want in (([pdf, "../x", "T"], "UPLOADFAIL bad-folder"), ([pdf, "Alta", "a/b"], "UPLOADFAIL bad-title"),
                       ([os.path.join(tmp, "nope.pdf"), "Alta", "T"], "UPLOADFAIL no-file"),
                       ([os.path.join(REPO, "DELIVER.md"), "Alta", "T"], "UPLOADFAIL not-a-pdf")):
        rc, o, e = run([IPAD, "put"] + args, env)
        t(f"ipad put: {want}", rc == 0 and o == want, o)
    t("ipad put: nothing written outside iCloud Drive/Alta", sorted(os.listdir(root)) == ["Alta"], os.listdir(root))

    out = os.path.join(tmp, "ipad-out")
    rc, o, e = run([IPAD, "pull", "Alta", "Missing", out], env)
    t("ipad pull: missing -> NOTSYNCED, exit 0", rc == 0 and o == "NOTSYNCED" and e, o)
    rc, o, e = run([IPAD, "pull", "Alta", "Evicted", out], env)
    t("ipad pull: evicted, not downloaded in time -> NOTSYNCED", rc == 0 and o == "NOTSYNCED", o)
    t("ipad pull: brctl download asked for the evicted file",
      os.path.exists(os.path.join(tmp, "fakebin/brctl.log")) and "download" in open(os.path.join(tmp, "fakebin/brctl.log")).read())
    rc, o, e = run([IPAD, "pull", "Alta", "Brief", out], env)
    t("ipad pull: identical bytes -> NONE", rc == 0 and o == "NONE", o)
    rc, o, e = run([IPAD, "pull", "Alta", "Brief"], env)
    t("ipad: usage error -> exit 2, no marker", rc == 2 and o == "", f"{rc} {o!r}")
    if not venv_ok:
        skip("ipad pull page diff", f"no pymupdf venv at {VENV_PY}")
        return
    venv(RESAVE, pdf, dest + ".tmp"); os.replace(dest + ".tmp", dest)
    rc, o, e = run([IPAD, "pull", "Alta", "Brief", out], env)
    t("ipad pull: re-saved without visible change -> NONE", rc == 0 and o == "NONE", f"{o!r} {e[-200:]!r}")
    venv(INK, pdf, "1", dest + ".tmp"); os.replace(dest + ".tmp", dest)
    rc, o, e = run([IPAD, "pull", "Alta", "Brief", out], env)
    t("ipad pull: ink on page 2 -> ANNOTATED 1", rc == 0 and o == "ANNOTATED 1", f"{o!r} {e[-200:]!r}")
    t("ipad pull: annotated.pdf and page-2.png only", sorted(os.listdir(out)) == ["annotated.pdf", "page-2.png"],
      os.listdir(out))
    out2 = os.path.join(tmp, "ipad-out-degraded")
    env2 = dict(env, ALTA_RMC_PYTHON=os.path.join(tmp, "no-such-python"))
    rc, o, e = run(["/usr/bin/python3", "-I", IPAD, "pull", "Alta", "Brief", out2], env2)
    has_fitz = subprocess.run(["/usr/bin/python3", "-I", "-c", "import pymupdf"], capture_output=True).returncode == 0
    if has_fitz:
        skip("ipad pull degraded mode", "system python has pymupdf")
    else:
        t("ipad pull: no pymupdf -> ANNOTATED 0 + WARN, annotated.pdf copied",
          rc == 0 and o == "ANNOTATED 0" and "WARN" in e and os.path.isfile(os.path.join(out2, "annotated.pdf")), f"{o!r} {e!r}")


def test_briefing_render(tmp):
    if not os.access(CHROME, os.X_OK):
        skip("briefing-render hook", "no Chrome")
        return
    d = os.path.join(tmp, "render")
    os.makedirs(d)
    body = os.path.join(d, "body.html")
    open(body, "w").write("<h1>Test brief</h1><p>contract test</p>")
    log = os.path.join(tmp, "render-rmapi.log")
    fake = os.path.join(tmp, "fakebin/rmapi-render")
    write_exec(fake, f"#!/bin/sh\necho \"$@\" >> '{log}'\nexit 0\n")
    # real HOME: headless Chrome exits 1 with an empty temp HOME (it still writes the PDF). Every write of the render
    # stays in tmp: ALTA_RMAPI is a fake, the iPad root and state dir are temp dirs.
    base = {"HOME": REAL_HOME, "PATH": "/usr/bin:/bin", "ALTA_RMAPI": fake}
    rc, o, e = run(["/bin/zsh", RENDER, body, "Brief R"], base, timeout=120)
    t("render default (no target): rmapi put to /Alta, unchanged", rc == 0 and o == os.path.join(d, "Brief R.pdf")
      and os.path.exists(log) and open(log).read().strip() == f"put {os.path.join(d, 'Brief R.pdf')} /Alta", f"{rc} {o!r} {e!r}")
    root = os.path.join(tmp, "icloud-render")
    os.makedirs(root)
    env = dict(base, BRIEFING_DELIVERY_TARGET="ipad", ALTA_IPAD_ROOT=root, ALTA_IPAD_STATE=os.path.join(tmp, "st-r"))
    rc, o, e = run(["/bin/zsh", RENDER, body, "Brief I"], env, timeout=120)
    t("render target ipad: PDF lands in iCloud Drive/Alta, rmapi not called",
      rc == 0 and o == os.path.join(d, "Brief I.pdf") and os.path.isfile(os.path.join(root, "Alta", "Brief I.pdf"))
      and open(log).read().count("put") == 1, f"{rc} {o!r} {e!r}")
    rc, o, e = run(["/bin/zsh", RENDER, body, "Brief I"], env, timeout=120)
    t("render target ipad, same title again: UPLOADFAIL <pdf>, exit 2", rc == 2 and o == f"UPLOADFAIL {os.path.join(d, 'Brief I.pdf')}"
      and "exists" in e, f"{rc} {o!r} {e!r}")
    rc, o, e = run(["/bin/zsh", RENDER, body, "Brief N"], dict(base, BRIEFING_DELIVERY_TARGET="nope"), timeout=120)
    t("render unknown target: UPLOADFAIL no-backend, PDF kept", rc == 2 and "no-backend" in e
      and os.path.isfile(os.path.join(d, "Brief N.pdf")), f"{rc} {o!r} {e!r}")


def main():
    tmp = tempfile.mkdtemp(prefix="deliver-contract-")
    try:
        venv_ok = have_venv()
        pdf = os.path.join(tmp, "fixture.pdf")
        if venv_ok:
            venv(MAKE_PDF, pdf)
        else:
            open(pdf, "wb").write(MINIMAL_PDF)
        test_declarations()
        if os.access(RM, os.X_OK):
            test_remarkable(tmp, pdf, venv_ok)
        else:
            skip("remarkable backend", f"no package clone at {MOD('remarkable')}")
        test_ipad(tmp, pdf, venv_ok)
        if "--no-render" in sys.argv[1:]:
            skip("briefing-render hook", "--no-render")
        elif not os.path.isfile(RENDER):
            skip("briefing-render hook", f"no workflow at {MOD('briefing')}")
        else:
            test_briefing_render(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    ok = all(results)
    print(f"{'OK' if ok else 'FAIL'} deliver contract: {sum(results)}/{len(results)} passed, {len(skips)} skipped")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
