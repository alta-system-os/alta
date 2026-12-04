// Alta.app after the film: the team onboarding (each agent asks its own questions) and the owner's dashboard.
// Real install/onboarding/server.py with --chat demo (never the owner's live agents), temp answers/state/chats.
// 1. Routing: fresh state goes to the film; once the film is seen, straight to the team.
// 2. Meet: Daemon, Architect, Operator, Reviewer, Guardian in turn, answers POSTed and saved 0600; a reload resumes.
// 3. Dashboard: team, next steps from the answers, demo chat with the Daemon and the Operator, history kept 0600.
// 4. Settings: change one agent's answer. 5. Restart: lands on the dashboard with the history. 6. Narrow window fits.
// Usage: node install/tests/app-browser.cjs   (from the repo root; needs Google Chrome)
'use strict';
const {spawn} = require('child_process');
const http = require('http');
const fs = require('fs'), os = require('os'), path = require('path');
const {chrome, sleep, ROOT} = require('./cdp.cjs');
const PAGE = path.join(ROOT, 'install/onboarding/journey/index.html');

(async () => {
  const c = await chrome('app-'), shots = [];
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'alta-app-'));
  const F = n => path.join(tmp, n), read = n => JSON.parse(fs.readFileSync(F(n), 'utf8'));
  let server;
  // a stand-in for the Telegram Bot API: one good token, a forum group seen on the second getUpdates
  const GOOD = '123456:' + 'A'.repeat(35), KEY = 'sk-proj-' + 'k'.repeat(40), calls = [];
  let updates = 0;
  const tg = http.createServer((req, res) => { let body = ''; req.on('data', d => body += d); req.on('end', () => {
    const m = req.url.match(/^\/bot([^/]+)\/(\w+)$/) || [], [, tok, method] = m; calls.push(method);
    const send = (code, o) => { res.writeHead(code, {'Content-Type': 'application/json'}); res.end(JSON.stringify(o)); };
    if (tok !== GOOD) return send(401, {ok: false, description: 'Unauthorized'});
    if (method === 'getMe') return send(200, {ok: true, result: {id: 42, is_bot: true, username: 'nova_home_bot'}});
    // "Done, check" five times: not in a group, Topics off, not an admin, no Manage Topics, no hello; then all set
    if (method === 'getUpdates') return send(200, {ok: true, result: ++updates < 2 ? [] : updates < 6 ? [
      {my_chat_member: {chat: {id: -1001234, type: 'supergroup', title: 'Nova HQ'}}}] : [
      {my_chat_member: {chat: {id: -1001234, type: 'supergroup', title: 'Nova HQ'}}},
      {message: {chat: {id: -1001234, type: 'supergroup'}, from: {id: 777, is_bot: false, first_name: 'Maya', username: 'maya_l'}, text: 'hello'}}]});
    if (method === 'getChat') return send(200, {ok: true, result: {id: -1001234, title: 'Nova HQ', is_forum: updates > 2}});
    if (method === 'getChatMember') return send(200, {ok: true, result: updates < 4 ? {status: 'member'} : {status: 'administrator', can_manage_topics: updates > 4}});
    send(404, {ok: false}); }); });
  await new Promise(r => tg.listen(0, '127.0.0.1', r));
  const TG_API = 'http://127.0.0.1:' + tg.address().port;
  const start = async (extra = []) => { const ready = F('ready' + Date.now());
    server = spawn('python3', [path.join(ROOT, 'install/onboarding/server.py'), '--page', PAGE, '--ready', ready,
      '--answers', F('onboarding.json'), '--state', F('app.json'), '--chats', F('chats.json'), '--chat', 'demo', '--idle-timeout', '300',
      '--telegram-handoff', F('telegram.json'), '--embeddings-handoff', F('embeddings.json'), ...extra],
      {stdio: 'ignore', env: {...process.env, ALTA_TELEGRAM_API: TG_API, ALTA_BOOTSTRAP_FULLNAME: 'Maya Lopez', ALTA_BOOTSTRAP_LOCALE: 'fr_FR', ALTA_BOOTSTRAP_TZ: 'Europe/Paris', ALTA_GALAXY_SITE: F('site')}});
    for (let i = 0; i < 100 && !fs.existsSync(ready); i++) await sleep(50);
    await sleep(50); return JSON.parse(fs.readFileSync(ready)).url; };
  try {
    // the owner's system pages: the galaxy has two inline scripts (data, code), rhythms one, no universe yet
    fs.mkdirSync(F('site'), {recursive: true});
    fs.writeFileSync(F('site') + '/index.html', '<!doctype html><title>g</title><script>window.D = {n: 2}</script><script>document.title = "galaxy " + D.n</script><a href="/app.html">Back</a>');
    fs.writeFileSync(F('site') + '/rhythms.html', '<!doctype html><title>r</title><script>document.title = "rhythms ok"</script>');
    fs.writeFileSync(F('site') + '/cycles.html', '<!doctype html><title>c</title><script>window.L = 1</script><script>document.title = "cycles ok"</script>');
    // ---- 1. routing
    fs.writeFileSync(F('onboarding.json'), '{"daemon_name":"Nova"}\n', {mode: 0o600});
    let url = await start(); const base = url.split('/?')[0];
    const p = await c.page(1440, 900);
    await p.go(url, 'body');
    if (await p.ev('location.pathname') !== '/welcome.html') throw Error('fresh state should open the film, got ' + await p.ev('location.pathname'));
    await p.ev('fetch("/api/state", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({film_seen: true})}).then(r => r.status)');
    await p.go(base + '/', 'body');
    if (await p.ev('location.pathname') !== '/app.html') throw Error('film seen: / should open the app');
    console.log('PASS routing: a fresh start opens the film; once seen, / opens the team');

    // ---- 2. meet the team
    await p.go(base + '/app.html?fast=1', '#ask');
    const q = () => p.ev('(document.querySelector("#ask .q") || {}).textContent || ""');
    const ready = () => p.until('document.querySelector("#ask button, #ask input")', 15000, 'a question');
    const opt = text => p.click(`#ask .opt:nth-child(${text})`);
    const plan = [
      // the setup first (alta-bootstrap's questions), before anything about what to build
      [/what's your name/, async () => { shots.push(await p.shot('meet-setup-name'));
        if (await p.ev('document.querySelector("#ask input").value') !== 'Maya Lopez') throw Error('owner name not prefilled from the Mac');
        await p.click('#ask .go'); }],
      [/Which language/, async () => { if (await p.ev('document.querySelector("#ask .chip").textContent') !== 'French') throw Error('Mac language not first');
        await p.click('#ask .chip:nth-child(1)'); }],
      [/Which time zone/, async () => { await p.click('#ask input'); await p.type('Paris'); await p.click('#ask .go');
        if (!/Europe\/Paris/.test(await p.ev('document.querySelector("#ask input").placeholder'))) throw Error('bad time zone accepted');
        await p.click('#ask .chip:nth-child(1)'); }],
      [/Which mind/, async () => { shots.push(await p.shot('meet-daemon-model'));
        if (!await p.ev('document.querySelector("#ask .opt:nth-child(4)").disabled')) throw Error('private cloud should be Soon'); await opt(2);
        // Claude chosen: one screen, and the onboarding holds until Claude really answers (demo: until the page is told so)
        await p.until('!document.getElementById("cconn").hidden', 5000, 'Connect Claude screen');
        await p.ev('window.st = {claude: false, codex: false, cli: true}; modelState = async () => st; claudeTest = async () => ({answer: "Bonjour Maya, I am Nova. I think with Claude now."}); 0');
        await p.until('/Sign in to Claude/.test(document.getElementById("ccSteps").textContent)', 5000, 'sign-in step');
        shots.push(await p.shot('meet-claude-connect'));
        await sleep(400);
        if (/build those maps/.test(await q()) || await p.ev('document.getElementById("cconn").hidden')) throw Error('moved on before Claude was connected');
        if (await p.ev('!!document.querySelector("#ccFoot .primary")')) throw Error('Continue offered before Claude answered');
        if (await p.ev('!document.getElementById("claudeGuide").hidden')) throw Error('second Claude card shown');
        await p.ev('st.claude = true; st.email = "maya@example.com"');
        await p.until('/Bonjour Maya/.test(document.getElementById("ccLog").textContent) && document.querySelector("#ccFoot .primary")', 5000, 'first answer from Claude');
        if (!/maya@example\.com/.test(await p.ev('document.getElementById("ccSteps").textContent'))) throw Error('account not shown');
        if (await p.ev('document.querySelectorAll("#cconn .chip").length')) throw Error('try chips on the Claude screen');
        shots.push(await p.shot('meet-claude-answered'));
        await p.click('#ccFoot .primary'); await p.until('document.getElementById("cconn").hidden', 3000, 'Claude screen closes'); }],
      [/build those maps/, async () => { shots.push(await p.shot('meet-setup-memory')); await opt(2); }],
      // the memory key, right here: a malformed one first, then a good one; handed to the installer, never in the answers
      [/Which one do you use/, () => opt(1)],
      [/Your OpenAI key/, async () => { shots.push(await p.shot('meet-memory-key'));
        if (await p.ev('document.querySelector("#ask input").type') !== 'password') throw Error('key field not hidden');
        if (await p.ev('document.querySelectorAll("#ask ol li").length') !== 3 || !await p.ev('document.querySelector("#ask .tgopen .go")')) throw Error('key steps');
        await p.click('#ask input'); await p.type('sk-short'); await p.click('#ask form .go');
        await p.until('[...document.querySelectorAll("#stream .note")].some(n => /look like an OpenAI key/.test(n.textContent))', 8000, 'bad key refused');
        await ready(); await p.click('#ask input'); await p.type(KEY); await p.click('#ask form .go'); }],
      [/1Password/, () => opt(1)],
      [/Where do you want to talk/, () => opt(1)],
      // Telegram, right here: a refused token, then the real one; the group check before and after the hello
      [/create my bot with @BotFather/, async () => { shots.push(await p.shot('meet-telegram-token'));
        if (await p.ev('document.querySelector("#ask input").type') !== 'password') throw Error('token field not hidden');
        if (!/\/newbot/.test(await p.ev('document.querySelector("#ask ol").textContent')) || await p.ev('document.querySelectorAll("#ask ol li").length') !== 5) throw Error('BotFather steps');
        if (!await p.ev('document.querySelector("#ask .tgopen img").naturalWidth')) throw Error('BotFather QR not shown');
        await p.click('#ask input'); await p.type('123456:' + 'B'.repeat(35)); await p.click('#ask form .go');
        await p.until('[...document.querySelectorAll("#stream .note")].some(n => /refused that token/.test(n.textContent))', 8000, 'refused token');
        await ready(); await p.click('#ask input'); await p.type(GOOD); await p.click('#ask form .go'); }],
      [/^In Telegram, on your Mac or your phone:$/, async () => {
        if (await p.ev('document.querySelectorAll("#ask ol li").length') !== 4) throw Error('group steps');
        // each check names the problem and lights up the step that fixes it
        for (const [re, lit] of [[/not in a group yet/, 0], [/Topics are off in "Nova HQ".*Edit.*switch on Topics/, 1], [/not an admin yet.*Add Admin/, 2],
                                 [/without Manage Topics.*switch on Manage Topics/, 2], [/All set in "Nova HQ".*send hello/, 3]]){
          await p.click('#ask .row .go');
          await p.until(`[...document.querySelectorAll("#stream .note")].some(n => ${re}.test(n.textContent))`, 8000, String(re));
          await ready();
          if (await p.ev('[...document.querySelectorAll("#ask ol li")].findIndex(l => l.classList.contains("lit"))') !== lit) throw Error('lit step for ' + re);
          if (lit === 1) shots.push(await p.shot('meet-telegram-topics-off')); }
        await p.click('#ask .row .go'); }],
      [/Nova HQ.*Maya \(@maya_l\).*Is this you/, () => opt(1)],
      [/like me to build/, async () => { shots.push(await p.shot('meet-architect')); await p.click('#ask input'); await p.type('Chasing unpaid invoices');
        await p.click('#ask .go'); }],
      [/briefing each morning/, () => opt(1)],
      ['reload'],
      [/When should it arrive/, () => p.click('#ask .chip:nth-child(3)')],
      [/What should it cover/, async () => { shots.push(await p.shot('meet-operator')); await p.click('#ask .go'); }],
      // no Google question here: the demo has no gog yet, and the window asks only once connecting can happen
      [/tablet/, () => opt(2)],
      [/updates/, async () => { shots.push(await p.shot('meet-reviewer')); await opt(1); }],
      [/^$/, async () => { shots.push(await p.shot('meet-guardian')); await p.click('#ask .go'); }],   // the rule: "Understood"
      [/copy of your memory/, () => opt(1)]];
    for (const [re, act] of plan){
      if (re === 'reload'){ await sleep(300); await p.go(base + '/app.html?fast=1', '#ask'); continue; }
      await ready(); const text = await q();
      if (!re.test(text)) throw Error(`expected ${re}, got "${text}"`); await act(); await sleep(120); }
    await p.until('[...document.querySelectorAll("#stream .primary")].some(b => !b.disabled)', 15000, 'finale');
    await sleep(1600); shots.push(await p.shot('meet-ready'));
    const want = {daemon_name: 'Nova', owner_name: 'Maya Lopez', language: 'French', timezone: 'Europe/Paris', embeddings: 'cloud',
      onepassword: 'yes', setup: 'done', model: 'claude', telegram: 'yes', first_priority: 'Chasing unpaid invoices', briefing: 'yes',
      briefing_time: '07:30', briefing_topics: "Today's meetings, Mail that needs me, Tasks due", tablet: 'ipad', updates: 'ask', backup: 'drive'};
    const hand = read('telegram.json');
    if (hand.token !== GOOD || hand.group !== '-1001234' || hand.owner_id !== '777') throw Error('telegram handoff: ' + Object.keys(hand));
    if ((fs.statSync(F('telegram.json')).mode & 0o777) !== 0o600) throw Error('telegram handoff not 0600');
    if (fs.readFileSync(F('onboarding.json'), 'utf8').includes(GOOD)) throw Error('token in the answers file');
    if (calls.filter(c => c === 'getMe').length !== 2) throw Error('getMe calls: ' + calls);
    const ek = read('embeddings.json');
    if (ek.provider !== 'openai' || ek.key !== KEY || (fs.statSync(F('embeddings.json')).mode & 0o777) !== 0o600) throw Error('memory key handoff');
    if (fs.readFileSync(F('onboarding.json'), 'utf8').includes(KEY)) throw Error('memory key in the answers file');
    console.log('PASS memory key: hidden field, malformed key refused, handed over 0600, never in the answers');
    console.log('PASS telegram: token hidden and checked (a refused one first), group seen after the hello, owner confirmed, handed over 0600, never in the answers');
    const saved = read('onboarding.json');
    if (JSON.stringify(Object.keys(saved).sort()) !== JSON.stringify(Object.keys(want).sort())) throw Error('saved keys: ' + Object.keys(saved));
    for (const k in want) if (saved[k] !== want[k]) throw Error(`saved ${k}: ${saved[k]}`);
    if ((fs.statSync(F('onboarding.json')).mode & 0o777) !== 0o600) throw Error('answers not 0600');
    if (read('app.json').met.join() !== 'daemon,architect,operator,reviewer,guardian') throw Error('met: ' + read('app.json').met);
    console.log('PASS meet: five agents in turn, setup first (name prefilled, bad time zone refused), 18 answers saved 0600 ("Later" saves nothing), the reload resumed mid-Operator');

    // ---- 3. dashboard + demo chat
    await p.click('#stream .primary');
    await p.until('!document.getElementById("home").hidden', 5000, 'home');
    if (read('app.json').onboarded !== true) throw Error('onboarded not saved');
    await p.until('document.querySelector("#team .st.on")', 6000, 'agents probed');
    const nexts = await p.ev('[...document.querySelectorAll("#nexts b")].map(b => b.textContent).join("|")');
    if (nexts.includes('Memory key')) throw Error('memory key still a next step: ' + nexts);
    for (const n of ['First build', 'Morning briefing', 'Mail and calendar', 'Connect Claude', 'iPad notes', 'Backups', '1Password']) if (!nexts.includes(n)) throw Error('next steps: ' + nexts);
    await sleep(800); shots.push(await p.shot('home'));
    await p.click('#text'); await p.type('Hello Nova'); await p.click('#send');
    await p.until('[...document.querySelectorAll("#log .msg")].some(m => /Nothing goes out in your name without your yes/.test(m.textContent))', 8000, 'demo reply');
    // "Done" checks a step off: out of the list, onto the done line, kept in the app state
    await p.ev('[...document.querySelectorAll("#nexts li")].find(li => /Backups/.test(li.textContent)).querySelector(".ndone").click()');
    await p.until('[...document.querySelectorAll("#nexts b")].every(b => b.textContent !== "Backups")', 3000, 'Backups checked off');
    if (!/Done: (Memory key, )?Backups$/.test(await p.ev('document.querySelector("#nexts .ok").textContent'))) throw Error('done line');
    if (!read('app.json').done.includes('backups')) throw Error('done not saved: ' + JSON.stringify(read('app.json')));
    await p.click('#nexts button');
    if (!/first build/.test(await p.ev('document.getElementById("text").value'))) throw Error('next step did not prefill the chat');
    await p.ev('document.getElementById("text").value = ""');
    await p.click('#team .mate:nth-child(3)');
    if (await p.ev('document.getElementById("chatName").textContent') !== 'Operator') throw Error('team click did not open the Operator');
    await p.click('#text'); await p.type('Move my 3pm'); await p.ev('document.getElementById("text").dispatchEvent(new KeyboardEvent("keydown", {key: "Enter", bubbles: true}))');
    await p.until('[...document.querySelectorAll("#log .msg")].some(m => /fold this into your day/.test(m.textContent))', 8000, 'operator reply');
    await sleep(500); shots.push(await p.shot('home-chat-operator'));
    const chats = read('chats.json');
    if (chats.daemon.length !== 2 || chats.operator.length !== 2 || chats.architect.length) throw Error('chats: ' + JSON.stringify(chats));
    if ((fs.statSync(F('chats.json')).mode & 0o777) !== 0o600) throw Error('chats not 0600');
    console.log('PASS dashboard: team awake, next steps from the answers, demo chats with the Daemon (button) and the Operator (Enter), history 0600');

    // ---- 4. settings: ask the Reviewer again
    await p.click('#gear'); await sleep(300); shots.push(await p.shot('settings'));
    await p.click('#sets .set:nth-child(4) .ghost');
    await ready(); if (!/updates/.test(await q())) throw Error('Reviewer did not ask again: ' + await q());
    await opt(2);
    await p.until('!document.getElementById("home").hidden', 8000, 'back home');
    if (read('onboarding.json').updates !== 'auto') throw Error('update choice not changed');
    console.log('PASS settings: Change re-runs one agent, the new answer is saved, back to the dashboard');

    // ---- 5. restart: straight to the dashboard, history kept
    server.kill(); await sleep(200);
    url = await start(); const p2 = await c.page(1440, 900);
    await p2.go(url, 'body'); await p2.until('location.pathname === "/app.html" && !document.getElementById("home").hidden', 8000, 'dashboard after restart');
    await p2.click('#team .mate:nth-child(3)');
    if (!await p2.ev('[...document.querySelectorAll("#log .msg")].some(m => m.textContent === "Move my 3pm")')) throw Error('history lost');
    console.log('PASS restart: the app opens on the dashboard, chat history kept');
    await p2.ev('connBase = {claude: false, codex: false, google: false, telegram: false}; connSeen = []; SYS.connected = {claude: true}; connCheck()');
    if (!await p2.ev('document.getElementById("conn").hidden')) throw Error('connected screen for Claude, which the owner did not set out to connect here');
    await p2.ev('connWant.add("google"); SYS.connected = {claude: true, gmail: true, calendar: true}; connCheck(); 0');
    if (await p2.ev('document.getElementById("conn").hidden')) throw Error('no connected screen when Google came through');
    if (!/is connected to Google/.test(await p2.ev('document.getElementById("connTitle").textContent'))) throw Error('connected title');
    shots.push(await p2.shot('connected-google'));
    if (await p2.ev('document.querySelectorAll("#conn .chip").length')) throw Error('try chips without an answer');
    await p2.click('#connClose'); if (!await p2.ev('document.getElementById("conn").hidden')) throw Error('connected screen did not close');
    await p2.ev('connCheck()'); if (!await p2.ev('document.getElementById("conn").hidden')) throw Error('connected screen shown twice');
    await p2.ev('document.getElementById("text").value = ""');
    console.log('PASS connected: Google coming through shows its screen once, no try chips');

    // ---- 5b. Claude chosen: wait until it is connected; or choose another mind
    await p2.ev('document.getElementById("home").hidden = true; document.getElementById("meet").hidden = false; A.model = "claude"; window.st = {claude: true, codex: false, cli: true}; modelState = async () => st; window.tries = 0; claudeTest = async () => (++tries < 2 ? {error: "Claude Code timed out"} : {answer: "Hello Maya."}); window.mw = modelWait(); 0');
    await p2.until('/Try again/.test(document.getElementById("ccSteps").textContent)', 5000, 'signed in but no answer: Try again');
    if (await p2.ev('!!document.querySelector("#ccFoot .primary")')) throw Error('Continue offered without an answer');
    shots.push(await p2.shot('claude-no-answer'));
    await p2.ev('[...document.querySelectorAll("#ccSteps button")].find(b => b.textContent === "Try again").click()');
    await p2.until('/Hello Maya/.test(document.getElementById("ccLog").textContent) && document.querySelector("#ccFoot .primary")', 5000, 'answer after Try again');
    await p2.click('#ccFoot .primary'); await p2.ev('mw');
    await p2.ev('st.claude = false; window.mw = modelWait(); 0');
    await p2.until('!document.getElementById("cconn").hidden && document.querySelector("#ccFoot .later")', 5000, 'Claude screen again');
    await p2.ev('document.querySelector("#ccFoot .later").click()');
    await p2.until('/Which mind instead/.test(document.getElementById("ask").textContent)', 5000, 'another mind');
    if (await p2.ev('[...document.querySelectorAll("#ask .opt b")].some(b => /^Claude/.test(b.textContent))')) throw Error('Claude offered again');
    await p2.ev('[...document.querySelectorAll("#ask .opt")].find(b => /On this Mac/.test(b.textContent)).click()'); await p2.ev('mw');
    if (read('onboarding.json').model !== 'local') throw Error('new mind not saved');
    await p2.ev('home()'); await sleep(300);
    await p2.ev('openChat("daemon"); chats.daemon = [{from: "daemon", text: "## Today\\n**Two** meetings and `npm test`:\\n- one\\n- two\\n\\n<img src=x onerror=window.pwned=1> [docs](https://example.com) [bad](javascript:alert(1))\\n```\\ncode <b>\\n```"}]; renderLog()');
    const mdOk = await p2.ev(`(() => { const m = document.querySelector("#log .msg.md"); return !!m && !!m.querySelector("h4") && m.querySelector("strong").textContent === "Two"
      && m.querySelectorAll("li").length === 2 && !m.querySelector("img, b") && m.querySelector("a").href === "https://example.com/" && m.querySelectorAll("a").length === 1
      && m.querySelector("pre code").textContent === "code <b>" && !window.pwned; })()`);
    if (!mdOk) throw Error('markdown not rendered safely: ' + await p2.ev('document.querySelector("#log .msg") && document.querySelector("#log .msg").innerHTML'));
    shots.push(await p2.shot('chat-markdown')); await p2.ev('chats.daemon = []; renderLog()');
    // ---- 5c. the chat steps aside for "Your system"; the system pages behind it
    await p2.ev('localStorage.removeItem("alta-chat")'); await p2.click('#chatHide'); await sleep(500);
    if (await p2.ev('!document.getElementById("chat").classList.contains("away") || document.getElementById("sys").hidden || document.getElementById("chatTab").hidden')) throw Error('chat did not step aside');
    await p2.until('/Day 23 of 29.7/.test(document.getElementById("srows").textContent)', 5000, 'system card');
    const sys = await p2.ev('document.getElementById("srows").textContent');
    for (const want of [/All clear · checked 4 min ago/, /RAM 36% free · disk 39% free/, /Build, since 1 Dec/, /the quarter suggests debug/, /Planning in 6\.7 days/, /new moon/, /waning crescent · 39% lit/, /Agents/])
      if (!want.test(sys)) throw Error('system card misses ' + want + ': ' + sys);
    if (/Stability window/.test(sys)) throw Error('a window without a ritual shown as the next ritual');
    if (await p2.ev('localStorage.getItem("alta-chat")') !== 'hidden') throw Error('choice not kept');
    if (await p2.ev('["goGalaxy", "goRhythms", "goBody", "goUniverse"].map(i => document.getElementById(i).disabled).join()') !== "false,false,true,true")
      throw Error('page buttons do not follow the pages that exist');
    if (!/ready after the install/.test(await p2.ev('document.getElementById("goUniverse").textContent'))) throw Error('missing page not explained');
    if (!/the whole system/.test(await p2.ev('document.getElementById("goGalaxy").textContent'))) throw Error('built page lost its line');
    if (!/^Builds what Alta.* · Wood$/.test(await p2.ev('[...document.querySelectorAll("#team .mate small")][1].textContent'))) throw Error('role should come before the element');
    shots.push(await p2.shot('home-system'));
    // automations: what runs (pause/resume) and what the owner can turn on, from the top button
    if (await p2.ev('document.getElementById("autosBtn").hidden')) throw Error('Automations button hidden at home');
    await p2.click('#autosBtn'); await p2.until('document.querySelectorAll("#autoRun .auto").length && document.querySelectorAll("#autoCat .auto").length', 8000, 'automations sheet');
    shots.push(await p2.shot('automations'));
    const was = await p2.ev('document.querySelector("#autoRun .auto button").getAttribute("aria-pressed")');
    await p2.click('#autoRun .auto button'); await p2.until(`document.querySelector("#autoRun .auto button").getAttribute("aria-pressed") !== "${was}"`, 5000, 'automation toggled');
    await p2.click('#autosClose'); if (!await p2.ev('document.getElementById("autos").hidden')) throw Error('automations sheet did not close');
    console.log('PASS automations: what runs can be paused, what can be turned on is listed');
    const pg = await p2.ev(`Promise.all(["/galaxy.html", "/rhythms.html", "/universe.html", "/cycles.html", "/body.html"].map(u => fetch(u).then(r => r.status + " " + (r.headers.get("Content-Security-Policy").match(/script-src ([^;]*)/) || [])[1])))`);
    if (!/^200 'sha256-[^ ']+' 'sha256-[^ ']+'$/.test(pg[0]) || !/^200 'sha256-[^ ']+'$/.test(pg[1]) || !/^404/.test(pg[2])
        || !/^200 'sha256-[^ ']+' 'sha256-[^ ']+'$/.test(pg[3]) || !/^404/.test(pg[4])) throw Error('system pages: ' + pg.join(' | '));
    await p2.ev('location.href = "/galaxy.html"; 0'); await p2.until('document.title === "galaxy 2"', 5000, 'galaxy page scripts run under its CSP');
    await p2.ev('history.back(); 0'); await p2.until('document.getElementById("sys") && !document.getElementById("home").hidden', 8000, 'back to the dashboard');
    await p2.until('!document.getElementById("sys").hidden', 5000, 'card kept after reload');
    await p2.click('#chatTab'); await sleep(450);
    if (await p2.ev('document.getElementById("chat").classList.contains("away") || !document.getElementById("sys").hidden')) throw Error('tab did not bring the chat back');
    console.log('PASS system card: the chat hides and comes back, health, mode, next ritual and cycle tech first, page buttons follow the pages, CSP pins every script');
    console.log('PASS markdown: headings, bold, code, lists and https links rendered as elements; raw HTML and javascript: links stay text');
    console.log('PASS model wait: holds until Claude really answers (Try again on no answer), shows the answer; another mind can be chosen');

    // ---- 6. waiting while the install runs: a tip tied to the step, a question to keep for the chat
    server.kill(); await sleep(200);
    fs.writeFileSync(F('app.json'), JSON.stringify({film_seen: true, met: ['daemon', 'architect', 'operator', 'reviewer', 'guardian']}), {mode: 0o600});
    fs.writeFileSync(F('status'), 'Telegram (your agents\' chat)\n'); fs.writeFileSync(F('progress'), '17 24\n');
    url = await start(['--status', F('status'), '--done', F('done.json')]); const p3 = await c.page(1440, 900);
    await p3.go(url, 'body'); await p3.go(url.split('/?')[0] + '/app.html?fast=1', 'body');
    await p3.until('document.querySelector(".wtry")', 8000, 'waiting panel');
    if (!/talk to you from my phone/.test(await p3.ev('document.querySelector(".wtry").textContent'))) throw Error('tip not tied to the Telegram step');
    if (!/step 17 of 24/.test(await p3.ev('document.querySelector(".wmeta").textContent'))) throw Error('progress missing');
    shots.push(await p3.shot('waiting'));
    await p3.click('.wtry'); fs.writeFileSync(F('done.json'), '{"ok": true, "fails": 0}');
    await p3.until('[...document.querySelectorAll("#stream .primary")].some(b => !b.disabled)', 8000, 'install done');
    await p3.click('#stream .primary'); await sleep(400);
    if (!/talk to you from my phone/.test(await p3.ev('document.getElementById("text").value'))) throw Error('picked question not in the chat box');
    console.log('PASS waiting: tip follows the install step, progress shown, the picked question waits in the chat box');

    // ---- 7. narrow window
    await p2.size(390, 844); await sleep(400); shots.push(await p2.shot('home-mobile'));
    if (await p2.ev('document.documentElement.scrollWidth > innerWidth')) throw Error('narrow overflow');
    if (c.errors.length) throw Error('page errors:\n' + c.errors.join('\n'));
    console.log('PASS no JS errors. Screenshots:\n  ' + shots.join('\n  '));
  } finally {
    if (server) server.kill(); tg.close();
    await c.close(); fs.rmSync(tmp, {recursive: true, force: true});
  }
})().catch(e => { console.error('FAIL', e.message || e); process.exitCode = 1; });
