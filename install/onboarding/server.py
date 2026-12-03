#!/usr/bin/env python3
"""Ephemeral, loopback-only welcome server. No packages, secrets or arbitrary files."""
import argparse
import hashlib
import http.cookies
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import shlex
import signal
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit, parse_qs
from urllib.request import Request, urlopen

CHOICES = {'telegram': ('yes', 'later'), 'briefing': ('yes', 'no'),
           'tablet': ('remarkable', 'ipad', 'none'), 'import_ai': ('yes', 'no'),
           # asked by the agents in the app (app.html, "meet your team"): the Daemon's mind, Reviewer's updates, Guardian's backup
           'model': ('local', 'claude', 'codex'), 'updates': ('ask', 'auto'), 'backup': ('drive', 'cloud', 'later'),
           # the setup the Daemon walks through first (install.sh hands it to alta-bootstrap): memory, 1Password, done
           'embeddings': ('local', 'cloud'), 'onepassword': ('yes', 'no'), 'setup': ('done',)}
# Same keys and limits as the journey page (install/onboarding/journey/index.html) and install.sh --answers.
TEXT = {'daemon_name': 24, 'briefing_time': 5, 'briefing_topics': 1000, 'first_priority': 140,
        'owner_name': 60, 'language': 40, 'timezone': 64}
TZ = re.compile(r'UTC|[A-Za-z_]+(?:/[A-Za-z0-9_+\-]+)+')   # alta-bootstrap TZ_RE
VOICE = re.compile(r'/voice/([nt]\d{2})\.mp3')
BOT = re.compile(r'[A-Za-z0-9_]{5,32}')
AFTER_DONE = 1800
CONSOLES = {'connectors': 'https://claude.ai/settings/connectors', 'openai-keys': 'https://platform.openai.com/api-keys',
            'voyage-keys': 'https://dashboard.voyageai.com/'}
# The app's own progress (not answers): film seen, which agents the owner has met, onboarding finished. 0600 JSON.
AGENTS = ('daemon', 'architect', 'operator', 'reviewer', 'guardian')
OPENCLAW_ID = {'daemon': 'main', 'architect': 'architect', 'operator': 'operator', 'reviewer': 'reviewer', 'guardian': 'guardian'}
CHAT_MAX = 4000        # one message, characters
CHAT_KEEP = 200        # messages kept per agent in the app's local history  # once the install is done, the end screen stays up this long (seconds), then the server exits


def read_done(path):
    """The installer's last word (written by install.sh): {ok, fails, telegram}. None while it still runs."""
    try:
        d = json.loads(Path(path).read_text())
    except (OSError, ValueError, TypeError):
        return None
    bot = d.get('telegram') if isinstance(d, dict) else None
    if not isinstance(d, dict) or not isinstance(d.get('ok'), bool):
        return None
    fails = d.get('fails') if isinstance(d.get('fails'), int) and 0 <= d.get('fails') < 100 else 0
    return {'ok': d['ok'], 'fails': fails, 'telegram': bot if isinstance(bot, str) and BOT.fullmatch(bot) else None,
            'stopped': d.get('stopped') is True}


def openclaw():
    extra = [os.path.expanduser(p) for p in ('~/.openclaw/bin', '~/.local/bin')] + ['/opt/homebrew/bin', '/usr/local/bin']
    return shutil.which('openclaw', path=os.pathsep.join([os.environ.get('PATH', '')] + extra))


def claude_cli():
    for p in (Path.home() / '.local' / 'bin' / 'claude', Path('/opt/homebrew/bin/claude'), Path('/usr/local/bin/claude')):
        if p.is_file() and os.access(p, os.X_OK):
            return str(p)
    return shutil.which('claude')


# shown at the top of the Claude window (same steps as install.sh and the card in Alta.app)
CLAUDE_STEPS = '  Connect Claude: 5 steps, about 2 minutes\n\n  1. Pick a look for Claude Code (any theme) and press Enter.\n  2. Choose "Claude account with subscription" (Pro or Max).\n  3. Your browser opens: sign in to Claude, then click Authorize.\n  4. Back here: press Enter through the notes, and answer Yes to trust the folder.\n  5. When the > prompt appears, you\'re signed in: type /exit, then close this window.\n\n  Then go back to Alta: your Daemon thinks with Claude from now on.\n'


def open_for_user(target, done):
    """Fixed commands only: Telegram's public bot page, or the OpenClaw Control UI (its token never reaches the page)."""
    if target == 'telegram' and done['telegram']:
        cmd = ['/usr/bin/open', 'https://t.me/' + done['telegram']]
    elif target == 'botfather':   # Telegram's own bot for making bots (fixed public URL)
        cmd = ['/usr/bin/open', 'https://t.me/BotFather']
    elif target in CONSOLES:   # fixed public pages: Claude's connectors, the API key pages
        cmd = ['/usr/bin/open', CONSOLES[target]]
    elif target == 'chat' and openclaw():
        cmd = [openclaw(), 'dashboard']
    elif target == 'claude' and claude_cli():
        # Claude Code's own sign-in, in a new Terminal window: a .command file needs no automation permission.
        f = Path.home() / '.config' / 'alta' / 'claude-signin.command'
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text('#!/bin/bash\ncd "$HOME/alta_system" 2>/dev/null || cd "$HOME"\nclear\ncat <<\'STEPS\'\n' + CLAUDE_STEPS + 'STEPS\nexec '
                     + shlex.quote(claude_cli()) + '\n')
        f.chmod(0o700)
        cmd = ['/usr/bin/open', '-a', 'Terminal', str(f)]
    else:
        return False
    subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return True


LANG_NAMES = {'en': 'English', 'fr': 'French', 'de': 'German', 'es': 'Spanish', 'it': 'Italian', 'pt': 'Portuguese',
              'nl': 'Dutch', 'th': 'Thai', 'ja': 'Japanese', 'zh': 'Chinese', 'ko': 'Korean', 'ru': 'Russian',
              'ar': 'Arabic', 'sv': 'Swedish', 'da': 'Danish', 'no': 'Norwegian', 'nb': 'Norwegian', 'fi': 'Finnish',
              'pl': 'Polish', 'tr': 'Turkish', 'vi': 'Vietnamese', 'id': 'Indonesian', 'he': 'Hebrew', 'hi': 'Hindi'}
_MAC = {}


def mac_defaults():
    """This Mac's own answers to the setup questions, as alta-bootstrap would default them: the account's full name,
    the language and the time zone. Read once; ALTA_BOOTSTRAP_* override them (tests), like in alta-bootstrap."""
    if _MAC:
        return _MAC
    def out(cmd):
        try:
            return subprocess.run(cmd, capture_output=True, text=True, timeout=3).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return ''
    name = os.environ.get('ALTA_BOOTSTRAP_FULLNAME')
    name = out(['/usr/bin/id', '-F']) if name is None else name
    loc = os.environ.get('ALTA_BOOTSTRAP_LOCALE')
    loc = (out(['/usr/bin/defaults', 'read', '-g', 'AppleLocale']) or os.environ.get('LANG', '')) if loc is None else loc
    tz = os.environ.get('ALTA_BOOTSTRAP_TZ')
    if not tz:
        try:
            tz = os.readlink('/etc/localtime').split('zoneinfo/', 1)[1]
        except (OSError, IndexError):
            tz = 'UTC'
    _MAC.update(name=name.strip()[:60], language=LANG_NAMES.get(re.split(r'[_\-.@]', loc or '')[0].lower(), 'English'),
                timezone=tz if TZ.fullmatch(tz) else 'UTC')
    return _MAC


def validate(data):
    if not isinstance(data, dict) or set(data) - (set(CHOICES) | set(TEXT)):
        raise ValueError('Only onboarding fields are accepted; never send credentials.')
    for key, value in data.items():
        if not isinstance(value, str) or not value.strip() or any(ord(c) < 32 and c != '\n' for c in value):
            raise ValueError('Please fill in each answer.')
        if key in CHOICES and value not in CHOICES[key]:
            raise ValueError('Choose one of the offered options.')
        if key in TEXT and len(value) > TEXT[key]:
            raise ValueError('That answer is too long.')
        if key == 'briefing_time' and not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', value):
            raise ValueError('Use a time such as 07:00.')
        if key == 'timezone' and not TZ.fullmatch(value.strip()):
            raise ValueError('Use a time zone such as Europe/Paris.')
    return {k: v.strip() for k, v in data.items()}


def atomic_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.onboarding-', dir=str(path.parent))
    try:
        with os.fdopen(fd, 'w') as f:
            json.dump(data, f, ensure_ascii=False)
            f.write('\n')
            f.flush()
            os.fsync(f.fileno())
        os.replace(name, path)  # temp file is 0600, even if the old file was permissive
    finally:
        if os.path.exists(name):
            os.unlink(name)


def read_answers(path):
    try:
        return validate(json.loads(Path(path).read_text()))
    except FileNotFoundError:
        return {}


def workflows(data):
    return ','.join((['briefing'] if data.get('briefing') == 'yes' else []) +
                    ([data['tablet']] if data.get('tablet') in ('remarkable', 'ipad') else []))


def static_page(path):
    # The journey page runs on the website too; served here it switches to app mode (saves to /api/answers).
    # Same placeholders as the alta-map build; these defaults work before there is a system to count.
    return (Path(path).read_text()
            .replace('<meta name="alta-mode" content="web">', '<meta name="alta-mode" content="app">')
            .replace('__OWNER_JSON__', '"there"')
            .replace('__BRAIN_JSON__', '"your Daemon"').replace('__PERIODS__', '[300,900,86400]')
            .replace('__STATS__', '{"modules":0,"running":0,"building":0,"pulsars":3,"pulsarsAlert":0,"ships":4}'))


# The owner's system pages, built by the engine (alta-map, alta-rhythm) and rebuilt while the app runs: read from disk on
# every request. Each inline script is pinned by its hash; the pages load nothing remote.
SITE_PAGES = {'/galaxy.html': 'index.html', '/rhythms.html': 'rhythms.html', '/universe.html': 'universe.html',
              '/body.html': 'body.html', '/cycles.html': 'cycles.html'}
DEMO_PULSE = {
    'pulse': {'age_s': 240, 'mem_free_pct': 36, 'disk_free_pct': 39, 'anomalies': [], 'warnings': 0,
              'failing_automations': 0, 'gateway_ok': True},
    'rhythm': {'cycle': {'day': 23.01, 'length': 29.74, 'next': {'name': 'Planning', 'at': '2026-12-09T00:51+00:00',
                                                                 'in_days': 6.73, 'sky': 'new moon'}},
               'next': [{'kind': 'earth', 'title': 'Stability window', 'sky': 'Earth interlude, end of autumn',
                         'at': '2026-12-03T20:50+00:00', 'in_days': 1.56, 'rituals': []},
                        {'kind': 'moon', 'title': 'Planning', 'sky': 'new moon', 'at': '2026-12-09T00:51+00:00',
                         'in_days': 6.73, 'rituals': [{'id': 'planning', 'name': 'Planning'}]}],
               'moon': {'phase': 'waning-crescent', 'label': 'waning crescent', 'age_days': 23.01, 'illumination': 0.389},
               'mode': {'suggested': 'debug', 'current': 'build', 'aligned': False,
                        'why': 'debug quarter: repair and simplify: fix what broke, cut what is unused'}},
    'mode': {'mode': 'build', 'since': '2026-12-01T12:41:18+0700', 'element': 'Wood',
             'says': 'build fast, breaking changes allowed with every caller updated'}}


NOT_BUILT = (b'<!doctype html><meta charset="utf-8"><title>Not ready yet</title><body style="margin:0;background:#08090A;'
             b'color:#E6E7EA;font:16px -apple-system,system-ui,sans-serif;display:grid;place-items:center;height:100vh">'
             b'<div style="text-align:center"><p>This page is built after the install, every 15 minutes.</p>'
             b'<p><a href="/app.html" style="color:#F3D7A6">\xe2\x80\xb9 Back to the dashboard</a></p></div></body>')


def galaxy_site():
    return Path(os.environ.get('ALTA_GALAXY_SITE') or Path.home() / '.local' / 'share' / 'galaxy' / 'site')


def site_page(route):
    """(body, [script hashes]) for a system page, None when it is not built yet."""
    import base64
    try:
        body = (galaxy_site() / SITE_PAGES[route]).read_bytes()
    except (OSError, KeyError):
        return None
    scripts = re.findall(rb'<script(?:\s[^>]*)?>(.*?)</script>', body, re.S)
    return body, [base64.b64encode(hashlib.sha256(s).digest()).decode() for s in scripts]


def alta_json(name, *argv):
    """stdout of ~/.local/bin/<name> ... --json, parsed; None when the tool is missing, slow or says nothing useful."""
    exe = Path(os.environ.get('ALTA_BIN') or Path.home() / '.local' / 'bin') / name
    if not os.access(exe, os.X_OK):
        return None
    try:
        out = subprocess.run([str(exe), *argv, '--json'], capture_output=True, text=True, timeout=5,
                             stdin=subprocess.DEVNULL).stdout
        d = json.loads(out)
        return d if isinstance(d, dict) else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def alta_map_live():
    """`alta-map live --write --json` (the live Alta Map), parsed; None when the tool is missing, slow or fails. Run with
    Homebrew's python3 first: the app starts without the owner's PATH, and alta-map needs python >= 3.11."""
    exe = Path(os.environ.get('ALTA_BIN') or Path.home() / '.local' / 'bin') / 'alta-map'
    if not exe.is_file():
        return None
    py = next((p for p in ('/opt/homebrew/bin/python3', '/usr/local/bin/python3') if os.access(p, os.X_OK)), 'python3')
    try:
        out = subprocess.run([py, str(exe), 'live', '--write', '--json'], capture_output=True, text=True, timeout=30,
                             stdin=subprocess.DEVNULL).stdout
        d = json.loads(out)
        return d if isinstance(d, dict) and d.get('galaxy') else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def read_pulse_status():
    """A subset of the lifecycle pulse (status.json): no hostname, no tailnet."""
    f = Path(os.environ.get('ALTA_LIFECYCLE_STATUS') or Path.home() / '.local' / 'share' / 'lifecycle' / 'status.json')
    try:
        d = json.loads(f.read_text())
        v = d.get('vitals') if isinstance(d.get('vitals'), dict) else {}
        auto = v.get('automations') if isinstance(v.get('automations'), dict) else {}
        num = lambda x: x if isinstance(x, (int, float)) and not isinstance(x, bool) else None
        return {'age_s': max(0, int(time.time() - d['ts_s'])) if num(d.get('ts_s')) else None,
                'mem_free_pct': num(v.get('mem_free_pct')), 'disk_free_pct': num(v.get('disk_free_pct')),
                'anomalies': [str(a)[:80] for a in d.get('anomalies') or [] if isinstance(a, str)][:10],
                'warnings': len(d.get('warnings') or []),
                'failing_automations': len(auto.get('failing') or []),
                'gateway_ok': v.get('gateway_ok') if isinstance(v.get('gateway_ok'), bool) else None}
    except (OSError, ValueError, TypeError, AttributeError):
        return None


def system_pulse(demo):
    pages = {k[1:-5]: (galaxy_site() / v).is_file() for k, v in SITE_PAGES.items()}
    if demo:
        return {**DEMO_PULSE, 'pages': pages}
    return {'pulse': read_pulse_status(), 'rhythm': alta_json('alta-rhythm', 'now'), 'mode': alta_json('alta-mode', 'get'),
            'pages': pages}


def read_state(path):
    """{film_seen, met, onboarded}; anything unreadable or unexpected counts as a fresh start."""
    try:
        d = json.loads(Path(path).read_text())
    except (OSError, ValueError):
        d = {}
    d = d if isinstance(d, dict) else {}
    met = d.get('met') if isinstance(d.get('met'), list) else []
    done = d.get('done') if isinstance(d.get('done'), list) else []
    return {'film_seen': d.get('film_seen') is True, 'met': [a for a in AGENTS if a in met],
            'onboarded': d.get('onboarded') is True, 'done': [x for x in done if isinstance(x, str) and STEP_ID.fullmatch(x)][:20]}


STEP_ID = re.compile(r'[a-z][a-z0-9_]{0,23}')   # a next step the owner marked done on the dashboard


def validate_state(data):
    if not isinstance(data, dict) or set(data) - {'film_seen', 'met', 'onboarded', 'done'}:
        raise ValueError('state')
    if 'done' in data and (not isinstance(data['done'], list) or len(data['done']) > 20
                           or any(not isinstance(x, str) or not STEP_ID.fullmatch(x) for x in data['done'])):
        raise ValueError('state')
    for k in ('film_seen', 'onboarded'):
        if k in data and not isinstance(data[k], bool):
            raise ValueError('state')
    if 'met' in data and (not isinstance(data['met'], list) or any(a not in AGENTS for a in data['met'])):
        raise ValueError('state')
    return data


DEMO_REPLIES = {
    'daemon': "I'm here. In this demo I can't act yet, but on your Mac I would take this, do most of it myself, "
              "and hand the rest to the right teammate. Nothing goes out in your name without your yes.",
    'architect': "Noted. I'd sketch a plan first, build the tool on a branch, and hand it to the Reviewer before you see it.",
    'operator': "On it. I'd fold this into your day and tell you only if something needs you.",
    'reviewer': "I'll check it before it lands. If something isn't right, it goes back, not to you.",
    'guardian': "Understood. Your secrets stay in the Keychain, and nothing goes out in your name without your yes.",
}


class Chats:
    """The app's own conversation history, one list per agent, kept on this Mac (0600). Replies come from
    `openclaw agent` (one session per agent, key agent:<id>:alta-app) or, in demo mode, from fixed lines."""

    def __init__(self, path, mode):
        self.path, self.mode, self.lock = Path(path).expanduser(), mode, threading.Lock()
        try:
            d = json.loads(self.path.read_text())
            self.data = {a: [m for m in d.get(a, []) if isinstance(m, dict)][-CHAT_KEEP:] for a in AGENTS}
        except (OSError, ValueError, AttributeError):
            self.data = {a: [] for a in AGENTS}
        for msgs in self.data.values():   # a reply that never came (app closed mid-turn) is not pending forever
            for m in msgs:
                if m.get('pending'):
                    m.update(pending=False, text='No reply (the app was closed). Ask again.', error=True)

    def snapshot(self):
        with self.lock:
            return json.loads(json.dumps(self.data))

    def _save(self):
        atomic_json(self.path, self.data)

    def send(self, agent, text):
        if agent not in AGENTS or not isinstance(text, str) or not text.strip() or len(text) > CHAT_MAX:
            raise ValueError('chat')
        if self.mode == 'off':
            raise ValueError('chat off')
        now = time.time()
        with self.lock:
            if any(m.get('pending') for m in self.data[agent]):
                raise ValueError('busy')
            self.data[agent].append({'from': 'you', 'text': text.strip(), 't': now})
            reply = {'from': agent, 'text': '', 't': now, 'pending': True}
            self.data[agent].append(reply)
            self.data[agent] = self.data[agent][-CHAT_KEEP:]
            self._save()
        threading.Thread(target=self._answer, args=(agent, text.strip(), reply), daemon=True).start()

    def _answer(self, agent, text, reply):
        error = False
        if self.mode == 'demo':
            time.sleep(1.2)
            out = DEMO_REPLIES[agent]
        else:
            oc = openclaw()
            try:
                # Fixed argv, the message on stdin (never on the command line). Plain output = the final reply text.
                r = subprocess.run([oc, 'agent', '--agent', OPENCLAW_ID[agent], '--session-key',
                                    'agent:%s:alta-app' % OPENCLAW_ID[agent], '--message-file', '-', '--timeout', '600'],
                                   input=text, capture_output=True, text=True, timeout=660) if oc else None
                out = (r.stdout.strip() if r and r.returncode == 0 else '') or ''
                if not out:
                    error = True
                    out = "I couldn't answer from here. Try again, or open the chat in OpenClaw." if oc else \
                          'OpenClaw is not installed yet, so I cannot answer here.'
            except (OSError, subprocess.SubprocessError):
                error, out = True, "I couldn't answer from here. Try again, or open the chat in OpenClaw."
        with self.lock:
            reply.update(text=out[:20000], pending=False, t=time.time(), **({'error': True} if error else {}))
            try:
                self._save()
            except OSError:
                pass


class Telegram:
    """The owner's bot, set up in the Alta window while the installer runs (install.sh step 12 takes over from here).
    The token arrives in one POST, is checked with getMe in this process (never in a process list, a log or the answers
    file), held in memory, and written once to the installer's private handoff file (0600, in its 0700 temp folder) with
    the group and the owner's Telegram id. install.sh reads that file, deletes it, and stores the token in OpenClaw."""
    TOKEN = re.compile(r'[0-9]{5,15}:[A-Za-z0-9_-]{30,64}')

    def __init__(self, handoff):
        self.path = Path(handoff) if handoff else None
        self.lock = threading.Lock()
        self.reset()

    def reset(self):
        self.token = self.bot = self.bot_id = self.group = self.title = self.sender = None

    def call(self, method, **params):
        api = os.environ.get('ALTA_TELEGRAM_API', 'https://api.telegram.org')
        req = Request(api + '/bot' + self.token + '/' + method, data=urlencode(params).encode() if params else None)
        try:
            with urlopen(req, timeout=20) as r:
                return json.loads(r.read(1 << 20))
        except HTTPError as e:   # Telegram answers errors as JSON too; the URL (with the token) is never shown
            try:
                return json.loads(e.read(1 << 16))
            except ValueError:
                return {}
        except (OSError, ValueError):
            return {}

    # What "Done, check" says for each problem, with the fix (Telegram's own menus, Mac and phone alike).
    EDIT = "tap the group's name at the top, then Edit (on Android, the pencil)"

    def check_group(self):
        """The latest group the bot is in, checked in the order the owner sets it up: in the group, Topics on, admin,
        Manage topics, a hello from the owner. -> (http code, reply); each problem is named with its fix."""
        upd = self.call('getUpdates', allowed_updates='["message","my_chat_member"]')
        if not upd.get('ok'):
            return 422, {'error': "Telegram didn't answer. Check your connection, then try again."}
        moved, chats = {}, []   # a group with Topics turned on becomes a supergroup with a new id
        for u in upd.get('result') or []:
            m = u.get('message') or {}
            if m.get('migrate_to_chat_id'):
                moved[(m.get('chat') or {}).get('id')] = m['migrate_to_chat_id']
            c = m.get('chat') or (u.get('my_chat_member') or {}).get('chat') or {}
            if c.get('type') in ('group', 'supergroup'):
                chats.append(c.get('id'))
        if not chats:
            return 422, {'error': f"I'm not in a group yet. Add @{self.bot} to your group as a member, then check again.", 'fix': 'add'}
        gid = chats[-1]
        for _ in range(3):
            gid = moved.get(gid, gid)
        chat = self.call('getChat', chat_id=gid).get('result') or {}
        mem = self.call('getChatMember', chat_id=gid, user_id=self.bot_id).get('result') or {}
        title = re.sub(r'[\x00-\x1f\x7f]', '', str(chat.get('title') or ''))[:80]
        where = f' "{title}"' if title else ''
        if not chat or mem.get('status') in (None, 'left', 'kicked'):
            return 422, {'error': f"I'm not in{where or ' your group'} anymore. Add @{self.bot} to the group again, then check.", 'fix': 'add'}
        if not chat.get('is_forum'):
            return 422, {'error': f"Topics are off in{where or ' the group'}. To turn them on: {self.EDIT}, then switch on Topics. Then check again.", 'fix': 'topics'}
        if mem.get('status') == 'member' or mem.get('status') == 'restricted':
            return 422, {'error': f"I'm in{where}, but not an admin yet. {self.EDIT.capitalize()}, then Administrators, Add Admin, choose @{self.bot}, keep Manage Topics on, and Save.", 'fix': 'admin'}
        if mem.get('status') == 'administrator' and not mem.get('can_manage_topics'):
            return 422, {'error': f"I'm an admin, but without Manage Topics. {self.EDIT.capitalize()}, then Administrators, tap @{self.bot}, switch on Manage Topics, and Save.", 'fix': 'rights'}
        self.group, self.title = gid, title
        self.sender = None
        for u in upd.get('result') or []:
            m = u.get('message') or {}
            f = m.get('from') or {}
            if (m.get('chat') or {}).get('id') in (gid, *[k for k, v in moved.items() if v == gid]) and not f.get('is_bot') and isinstance(f.get('id'), int):
                self.sender = f
        if not self.sender:
            return 200, {'title': self.title, 'sender': None}
        name = ' '.join(x for x in (self.sender.get('first_name'), self.sender.get('last_name')) if x)
        return 200, {'title': self.title, 'sender': {'name': re.sub(r'[\x00-\x1f\x7f]', '', name)[:80],
                                                     'username': str(self.sender.get('username') or '')[:32]}}

    def step(self, body):
        """-> (http code, reply). Steps: token, group, owner (yes/no), cancel."""
        if not self.path:
            return 409, {'error': 'Telegram is set up with your Daemon after the install.'}
        st = body.get('step')
        with self.lock:
            if st == 'cancel':
                self.reset()
                return 200, {'cancelled': True}
            if st == 'token':
                tok = body.get('token')
                if not isinstance(tok, str) or not self.TOKEN.fullmatch(tok.strip()):
                    return 422, {'error': "That doesn't look like a bot token. Copy the whole line BotFather sent, such as 123456:ABC..."}
                self.reset()
                self.token = tok.strip()
                me = self.call('getMe')
                if not me.get('ok') or not BOT.fullmatch(str((me.get('result') or {}).get('username', ''))):
                    self.reset()
                    return 422, {'error': 'Telegram refused that token. Copy it again from BotFather.'}
                self.bot, self.bot_id = me['result']['username'], me['result'].get('id')
                return 200, {'bot': self.bot}
            if not self.token:
                return 409, {'error': 'Paste your bot token first.'}
            if st == 'group':
                return self.check_group()
            if st == 'owner':
                if not self.group or not self.sender:
                    return 409, {'error': 'Check the group first.'}
                if body.get('yes') is not True:
                    self.sender = None
                    return 200, {'again': True}
                try:
                    atomic_json(self.path, {'token': self.token, 'group': str(self.group), 'owner_id': str(self.sender['id'])})
                except OSError:
                    return 500, {'error': 'Could not hand it to the installer. Your Daemon sets Telegram up with you later.'}
                bot = self.bot
                self.reset()
                return 200, {'done': True, 'bot': bot}
        return 400, {'error': 'Unknown step.'}


class EmbeddingsKey:
    """The OpenAI or Voyage key for cloud memory embeddings, pasted in the Alta window while the installer runs. Checked
    for its shape only (nothing is sent anywhere from here), never saved with the answers, written once to the
    installer's private handoff file (0600, in its 0700 temp folder). install.sh reads it, deletes it, gives it to
    alta-bootstrap in its environment only, then saves it in gbrain's own config file (0600), where gbrain reads keys."""
    SHAPE = {'openai': re.compile(r'sk-[A-Za-z0-9_-]{20,200}'), 'voyage': re.compile(r'pa-[A-Za-z0-9_-]{20,200}')}

    def __init__(self, handoff):
        self.path = Path(handoff) if handoff else None
        self.given = None

    def give(self, body):
        """-> (http code, reply)."""
        if not self.path:
            return 409, {'error': 'Your Daemon helps you add the key after the install.'}
        prov, key = body.get('provider'), body.get('key')
        if prov not in self.SHAPE:
            return 400, {'error': 'Choose OpenAI or Voyage.'}
        if not isinstance(key, str) or not self.SHAPE[prov].fullmatch(key.strip()):
            return 422, {'error': "That doesn't look like an OpenAI key (sk-...)." if prov == 'openai'
                         else "That doesn't look like a Voyage key (pa-...)."}
        try:
            atomic_json(self.path, {'provider': prov, 'key': key.strip()})
        except OSError:
            return 500, {'error': 'Could not hand it to the installer. Your Daemon helps you add it later.'}
        self.given = prov
        return 200, {'saved': True, 'provider': prov}


class GoogleLink:
    """Gmail and Google Calendar, native (packages/google: alta-google, over gog). The owner signs in to Google in their own
    browser; the token goes to the Keychain through alta-google, never through here. This only starts that sign-in and
    reads its status (email, state, which services): no token, no mail, no event ever passes through the server."""

    def __init__(self, demo=False):
        self.demo, self.lock, self.proc, self.url, self.error = demo, threading.Lock(), None, None, None
        self.cache, self.at = None, 0.0

    @staticmethod
    def binary():
        p = shutil.which('alta-google') or str(Path.home() / '.local/bin/alta-google')
        return p if os.access(p, os.X_OK) else None

    def status(self, live=False):
        """{installed, connecting, connected, email, state, services}; live checks with Google (at most every 60 s)."""
        b = self.binary()
        base = {'installed': bool(b) and not self.demo, 'connecting': self.connecting(), 'url': self.url if self.connecting() else None,
                'error': self.error}
        if not base['installed']:
            return {**base, 'connected': False, 'state': 'missing', 'services': {}}
        if not (self.cache and (not live or time.monotonic() - self.at < 60)) or self.connecting():
            try:
                r = subprocess.run([b, 'status', '--json'] + (['--live'] if live else []), capture_output=True, text=True,
                                   timeout=45, stdin=subprocess.DEVNULL)
                d = json.loads(r.stdout or '{}')
                keep = {k: d.get(k) for k in ('connected', 'email', 'state', 'services', 'service_errors')}
                self.cache = keep
                if live:
                    self.at = time.monotonic()
            except (OSError, subprocess.SubprocessError, ValueError):
                self.cache = self.cache or {'connected': False, 'state': 'unknown', 'services': {}}
        return {**base, **self.cache}

    def connecting(self):
        return bool(self.proc and self.proc.poll() is None)

    def connect(self, email=None, write=False):
        """Start `alta-google connect`: it opens Google's consent page in the owner's browser and waits for the answer
        on 127.0.0.1. Returns at once with the page's URL (to open it again); the dashboard polls status()."""
        b = self.binary()
        if self.demo or not b:
            return 409, {'error': 'Mail and calendar tools are not installed on this Mac yet.'}
        email = (email or '').strip() if isinstance(email, str) else ''
        if email and not re.fullmatch(r'[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,24}', email):
            return 400, {'error': 'That is not a Google address.'}
        with self.lock:
            if self.connecting():
                return 200, {'started': True, 'url': self.url}
            self.url, self.error, self.cache = None, None, None
            try:
                self.proc = subprocess.Popen([b, 'connect', '--json', '--timeout', '900'] + (['--email', email] if email else [])
                                             + (['--write'] if write else []),
                                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL, text=True)
            except OSError:
                return 500, {'error': 'Could not start the Google sign-in.'}
            line = self.proc.stdout.readline()   # {"event": "open", "url": ...} once the local callback listens
            try:
                ev = json.loads(line)
                url = ev.get('url', '')
                self.url = url if url.startswith('https://accounts.google.com/') else None
            except ValueError:
                pass
            threading.Thread(target=self._wait, daemon=True).start()
            return 200, {'started': True, 'url': self.url}

    def _wait(self):
        p = self.proc
        out, err = p.communicate()
        if p.returncode:
            msg = (err or '').strip().splitlines()[-1:] or ['Google sign-in did not finish.']
            self.error = msg[0][:200]
        self.cache, self.at, self.url = None, 0.0, None


def probe_system(info, demo):
    """Read-only, in the background: which core agents exist, the Telegram bot's public username. Runs at start and
    again while something is missing (see Recheck): the window opens before the installer has set OpenClaw up."""
    if demo:
        info.update(agents={a: True for a in AGENTS}, probed=True)
        return
    oc = openclaw()
    found = set()
    if oc:
        try:
            r = subprocess.run([oc, 'agents', 'list', '--json'], capture_output=True, text=True, timeout=60)
            found = {a.get('id') for a in json.loads(r.stdout) if isinstance(a, dict)}
        except (OSError, subprocess.SubprocessError, ValueError, TypeError, AttributeError):
            pass
    info['agents'] = {a: OPENCLAW_ID[a] in found for a in AGENTS}
    if oc and not info.get('telegram'):
        try:
            r = subprocess.run([oc, 'channels', 'status', '--probe', '--json'], capture_output=True, text=True, timeout=60)
            bot = json.loads(r.stdout)['channels']['telegram']['probe']['botInfo']['username']
            if isinstance(bot, str) and BOT.fullmatch(bot):
                info['telegram'] = bot
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
            pass
    info['probed'] = True


def model_signed_in(demo):
    """Read-only and cheap, for the onboarding's wait on the chosen mind: Claude Code signed in (its Keychain item exists;
    the secret is never read), Codex signed in, and whether the claude command is on this Mac yet."""
    if demo:
        return {'claude': False, 'codex': False, 'cli': False}
    home = Path.home()
    try:
        claude = subprocess.run(['/usr/bin/security', 'find-generic-password', '-s', 'Claude Code-credentials'],
                                capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        claude = False
    return {'claude': claude or (home / '.claude' / '.credentials.json').is_file(),
            'codex': (home / '.codex' / 'auth.json').is_file(), 'cli': bool(claude_cli())}


def probe_connected(info, demo):
    """Read-only: which next steps are already done on this Mac, so the dashboard checks them off by itself.
    Claude signed in (its Keychain item exists; the secret is never read), Codex signed in, and Gmail / Google Calendar
    connected natively (alta-google status) or to Claude (claude.ai connectors, as `claude mcp list` reports them).
    Nothing printed, nothing kept."""
    if demo:
        info['connected'] = {}
        return
    home = Path.home()
    c = dict(info.get('connected') or {})
    try:
        c['claude'] = subprocess.run(['/usr/bin/security', 'find-generic-password', '-s', 'Claude Code-credentials'],
                                     capture_output=True, timeout=10).returncode == 0 \
            or (home / '.claude' / '.credentials.json').is_file()
    except (OSError, subprocess.SubprocessError):
        c['claude'] = (home / '.claude' / '.credentials.json').is_file()
    c['codex'] = (home / '.codex' / 'auth.json').is_file()
    claude = shutil.which('claude') or next((str(p) for p in (home / '.local/bin/claude', Path('/opt/homebrew/bin/claude'))
                                             if p.is_file()), None)
    if c['claude'] and claude:
        try:
            out = subprocess.run([claude, 'mcp', 'list'], capture_output=True, text=True, timeout=60, cwd=str(home),
                                 stdin=subprocess.DEVNULL).stdout.lower()
            ok = [ln for ln in out.splitlines() if 'connected' in ln and 'not connected' not in ln and 'needs' not in ln]
            c['gmail'] = any('gmail' in ln for ln in ok)
            c['calendar'] = any('calendar' in ln for ln in ok)
        except (OSError, subprocess.SubprocessError):
            pass
    g = GoogleLink().status()   # native: alta-google (Keychain token), the same for every model
    sv = g.get('services') or {}
    c['google'] = {'connected': bool(g.get('connected')), 'email': g.get('email'), 'state': g.get('state'),
                   'installed': g.get('installed'), 'gmail': bool(g.get('connected') and sv.get('gmail')),
                   'calendar': bool(g.get('connected') and sv.get('calendar'))}
    c['gmail'] = bool(c.get('gmail')) or c['google']['gmail']
    c['calendar'] = bool(c.get('calendar')) or c['google']['calendar']
    info['connected'] = c


ROLES = {'daemon': 'the Daemon (Earth, the centre): talks with the owner, remembers, hands work to the right agent',
         'architect': 'Architect (Wood): builds what Alta does not do yet: custom tools, automations, integrations',
         'operator': 'Operator (Fire): runs the day: mail, calendar, tasks, the briefing, the pulse',
         'reviewer': 'Reviewer (Metal): checks every change and update before it lands',
         'guardian': 'Guardian (Water): secrets, backups; nothing leaves the Mac without the owner\'s yes'}
MAC_START, MAC_END = '<!-- alta:this-mac:start -->', '<!-- alta:this-mac:end -->'


def mac_context(info, answers):
    """The Daemon's view of this Mac, as Alta sees it: the team, the model, what is connected and what is not, the
    owner's next steps. Facts only, no secret, no value of any key."""
    c, a = info.get('connected') or {}, answers or {}
    yn = lambda v: 'yes' if v else 'no'
    lines = [MAC_START, '## This Mac (kept current by Alta.app; read it before saying what is or is not set up)', '',
             'Your team (OpenClaw agent ids in brackets):']
    for x in AGENTS:
        lines.append(f"- {ROLES[x]} [{OPENCLAW_ID[x]}]: {'set up' if (info.get('agents') or {}).get(x) else 'not set up yet'}")
    model = a.get('model') or 'unknown'
    lines += ['', f"Model: {model}. Claude Code signed in: {yn(c.get('claude'))}. Codex signed in: {yn(c.get('codex'))}.",
              f"Memory embeddings: {a.get('embeddings') or 'not chosen'}.",
              f"Telegram: {'@' + info['telegram'] if info.get('telegram') else 'not connected yet (the owner said ' + (a.get('telegram') or 'nothing') + ')'}.",
              '', 'Gmail and Google Calendar:',
              *(([f"- Connected natively for {(c.get('google') or {}).get('email') or 'the owner'}: "
                  f"Gmail {yn((c.get('google') or {}).get('gmail'))}, Calendar {yn((c.get('google') or {}).get('calendar'))}.",
                  '- Read them yourself with the google MCP tools (gog: gmail_search, gmail_get_message, gmail_get_thread,',
                  '  calendar_events), or `alta-google mail` / `alta-google events` in a shell. Read only: never send;',
                  '  nothing leaves without a yes.']
                 if (c.get('google') or {}).get('connected') else [])),
              *(["- Connected to the owner's Claude account (claude.ai connectors): "
                 f"Gmail {yn(c.get('gmail'))}, Calendar {yn(c.get('calendar'))}.",
                 '- Those connectors belong to that Claude account and work in Claude and Claude Code. They are not tools',
                 '  of this OpenClaw agent: when the owner says "I connected Gmail", that is true. Say so, and say that you',
                 '  cannot read it yourself yet (the owner can connect Google natively from the Alta app). Never answer that it',
                 '  is not connected.'] if (c.get('gmail') or c.get('calendar')) and not (c.get('google') or {}).get('connected')
                else [] if (c.get('google') or {}).get('connected') else ['- Not connected yet.']),
              '', 'Owner\'s answers in Alta (~/.config/alta/onboarding.json): ' +
              ', '.join(f'{k}={a[k]}' for k in ('first_priority', 'briefing', 'briefing_time', 'tablet', 'backup', 'updates',
                                                 'onepassword', 'import_ai') if a.get(k)) + '.',
              MAC_END]
    return '\n'.join(lines) + '\n'


def write_mac_context(info, answers_path):
    """Keep the managed block in the Daemon's TOOLS.md current (OpenClaw loads TOOLS.md into every turn). Only the
    block between the markers is ever rewritten; the rest of the file is the owner's and the Daemon's."""
    ws = Path(os.environ.get('ALTA_DAEMON_WORKSPACE') or Path.home() / '.openclaw' / 'workspace')
    if not ws.is_dir():
        return
    try:
        answers = read_answers(answers_path)
    except (ValueError, OSError):
        answers = {}
    block, f = mac_context(info, answers), ws / 'TOOLS.md'
    try:
        old = f.read_text() if f.is_file() else '# TOOLS.md - Local notes\n\n'
    except OSError:
        return
    if MAC_START in old and MAC_END in old:
        i, j = old.index(MAC_START), old.index(MAC_END) + len(MAC_END)
        new = old[:i] + block.rstrip('\n') + old[j:]
    else:
        new = old.rstrip('\n') + '\n\n' + block
    if new != old:
        tmp = f.with_name('.TOOLS.md.alta')
        tmp.write_text(new)
        os.replace(tmp, f)


def serve(args):
    import base64
    # Every page is one file with one inline script, pinned by its hash in the CSP. No remote assets, eval or frames.
    pages = {}
    here = Path(__file__).resolve().parent
    app_page = Path(args.app_page) if args.app_page else here / 'app' / 'app.html'
    for route, src in (('/welcome.html', args.page), ('/app.html', app_page)):
        if src and Path(src).is_file():
            body = static_page(src).encode()
            script = re.search(rb'<script>(.*?)</script>', body, re.S).group(1)
            pages[route] = (body, base64.b64encode(hashlib.sha256(script).digest()).decode())
    token, session = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    used = False
    last_activity = time.monotonic()
    answers_path = Path(args.answers).expanduser()
    state_path = Path(args.state).expanduser()
    voice_dir = Path(args.page).resolve().parent / 'voice'
    chat_mode = args.chat or ('openclaw' if openclaw() else 'off')
    chats = Chats(args.chats, chat_mode)
    probing = threading.Lock()
    last_probe = [time.monotonic()]
    connecting = threading.Lock()
    last_connected = [0.0]
    pulse_lock, pulse_cache = threading.Lock(), [0.0, None]
    map_lock, map_cache = threading.Lock(), [0.0, None, b'']

    def recheck_connected():
        """Next steps (Claude, Codex, Gmail, Calendar): looked at again at most every 30 s, in the background."""
        if time.monotonic() - last_connected[0] < float(os.environ.get('ALTA_CONNECTED_SECONDS', '30')) \
                or not connecting.acquire(blocking=False):
            return
        last_connected[0] = time.monotonic()

        def run():
            try:
                probe_connected(info, chat_mode == 'demo')
                if chat_mode == 'openclaw' and info['probed']:
                    write_mac_context(info, answers_path)
            except OSError:
                pass
            finally:
                connecting.release()
        threading.Thread(target=run, daemon=True).start()

    def recheck():
        """The window opens early in the install, before OpenClaw and the agents exist: while chat is off or an agent
        is missing, look again (at most every 15 s, in the background) so the dashboard wakes up once they are there."""
        nonlocal chat_mode
        if args.chat or (chat_mode == 'openclaw' and info['probed'] and all(info['agents'].values())):
            return
        if time.monotonic() - last_probe[0] < float(os.environ.get('ALTA_RECHECK_SECONDS', '15')) or not probing.acquire(blocking=False):
            return
        last_probe[0] = time.monotonic()
        if chat_mode == 'off' and openclaw():
            chat_mode = chats.mode = 'openclaw'

        def run():
            try:
                probe_system(info, False)
            finally:
                probing.release()
        threading.Thread(target=run, daemon=True).start()
    # the handoff file sits next to the installer's status file (its private temp folder); none once the app runs alone
    telegram = Telegram(args.telegram_handoff or (Path(args.status).with_name('telegram.json') if args.status else None))
    google = GoogleLink(chat_mode == 'demo')
    embkey = EmbeddingsKey(args.embeddings_handoff or (Path(args.status).with_name('embeddings.json') if args.status else None))
    info = {'agents': {}, 'telegram': None, 'probed': False, 'connected': {}}
    threading.Thread(target=probe_system, args=(info, chat_mode == 'demo'), daemon=True).start()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *unused):
            pass  # never log the one-use URL or answers

        def setup(self):
            super().setup()
            self.connection.settimeout(3)

        def reply(self, code, body=b'', mime='application/json', headers=None, digest=None):
            self.send_response(code)
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.send_header('Content-Type', mime)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.send_header('X-Content-Type-Options', 'nosniff')
            digests = [digest] if isinstance(digest, str) else digest or []
            script = " ".join("'sha256-" + d + "'" for d in digests) or "'none'"
            self.send_header('Content-Security-Policy', "default-src 'none'; script-src " + script + "; style-src 'unsafe-inline'; connect-src 'self'; media-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            self.end_headers()
            self.wfile.write(body)

        def authorized(self):
            if self.headers.get('Host') != host:
                return False
            try:
                cookies = http.cookies.SimpleCookie(self.headers.get('Cookie', ''))
                return secrets.compare_digest(cookies['alta_onboarding'].value, session)
            except (KeyError, http.cookies.CookieError):
                return False

        def done(self):
            d = read_done(args.done) if args.done else None
            if d and not d['telegram'] and info.get('telegram'):
                d['telegram'] = info['telegram']
            return d

        def do_GET(self):
            nonlocal used, last_activity
            url = urlsplit(self.path)
            supplied = parse_qs(url.query).get('token', [''])[0]
            if url.path == '/' and self.headers.get('Host') == host and not used and secrets.compare_digest(supplied, token):
                used = True
                last_activity = time.monotonic()
                self.reply(303, headers={'Location': '/start', 'Set-Cookie': 'alta_onboarding=' + session + '; HttpOnly; SameSite=Strict; Path=/'})
                return
            if not self.authorized():
                self.reply(403)
                return
            if url.path in ('/', '/start'):
                # First run: the film. Seen once: straight to the team (onboarding), then the owner's dashboard.
                st = read_state(state_path)
                target = '/app.html' if '/app.html' in pages and st['film_seen'] else '/welcome.html'
                self.reply(303, headers={'Location': target})
            elif url.path in pages:
                last_activity = time.monotonic()
                body, digest = pages[url.path]
                self.reply(200, body, 'text/html; charset=utf-8', digest=digest)
            elif url.path in SITE_PAGES:
                page = site_page(url.path)
                if page:
                    last_activity = time.monotonic()
                    self.reply(200, page[0], 'text/html; charset=utf-8', digest=page[1])
                else:   # not built yet: no blank window in the app, a way back (no script needed)
                    self.reply(404, NOT_BUILT, 'text/html; charset=utf-8')
            elif url.path == '/api/pulse':
                with pulse_lock:   # the tools run at most once a minute, whatever the number of windows
                    if not pulse_cache[1] or time.monotonic() - pulse_cache[0] > 60:
                        pulse_cache[:] = [time.monotonic(), system_pulse(chat_mode == 'demo')]
                    body = json.dumps(pulse_cache[1]).encode()
                self.reply(200, body)
            elif url.path == '/api/map':
                # The live Alta Map (galaxy, body and cycles data): `alta-map live --write` at most every 10 s, whatever
                # the number of windows; it rewrites the pages on disk when the structure changed, so a reload shows it.
                with map_lock:
                    if time.monotonic() - map_cache[0] > 10:
                        d = None if chat_mode == 'demo' else alta_map_live()
                        map_cache[:] = [time.monotonic(), (d or {}).get('version'),
                                        json.dumps(d, separators=(',', ':')).encode() if d else b'']
                    body = map_cache[2]
                if not body:
                    self.reply(404, b'{"error":"The map is not built yet."}')
                elif self.headers.get('If-None-Match') == '"%s"' % hashlib.sha1(body).hexdigest()[:16]:
                    self.reply(304)
                else:
                    self.reply(200, body, headers={'ETag': '"%s"' % hashlib.sha1(body).hexdigest()[:16]})
            elif url.path == '/api/answers':
                try:
                    self.reply(200, json.dumps(read_answers(answers_path)).encode())
                except (ValueError, OSError):
                    self.reply(409, b'{"error":"Saved answers need attention in chat."}')
            elif url.path == '/api/state':
                self.reply(200, json.dumps(read_state(state_path)).encode())
            elif url.path == '/api/system':
                recheck()
                recheck_connected()
                # What the dashboard shows about this Mac: which agents exist, how chat replies are made, Telegram.
                self.reply(200, json.dumps({'agents': info['agents'], 'probed': info['probed'], 'chat': chat_mode,
                                            'telegram': info.get('telegram'), 'installing': bool(args.status),
                                            'mac': mac_defaults(),
                                            'telegram_setup': bool(telegram.path) and not (args.done and read_done(args.done)),
                                            'embeddings_setup': bool(embkey.path) and not (args.done and read_done(args.done)),
                                            'embeddings_key': embkey.given,
                                            'connected': info.get('connected') or {}}).encode())
            elif url.path == '/api/model':
                m = model_signed_in(chat_mode == 'demo')
                if m['claude'] or m['codex']:   # the dashboard's next steps catch up at once
                    info['connected'] = {**(info.get('connected') or {}), **{k: True for k in ('claude', 'codex') if m[k]}}
                self.reply(200, json.dumps(m).encode())
            elif url.path == '/api/google':
                self.reply(200, json.dumps(google.status(live=parse_qs(url.query).get('live') == ['1'])).encode())
            elif url.path == '/api/chats':
                self.reply(200, json.dumps(chats.snapshot()).encode())
            elif VOICE.fullmatch(url.path):
                # Narration only: fixed names, one directory, no traversal. Missing files: the page shows subtitles.
                try:
                    self.reply(200, (voice_dir / (VOICE.fullmatch(url.path).group(1) + '.mp3')).read_bytes(), 'audio/mpeg')
                except OSError:
                    self.reply(404)
            elif url.path == '/api/status':
                if args.parent and not args.done or args.parent and not Path(args.done).exists():
                    last_activity = time.monotonic()  # polling counts only while the installer runs (it ends; --parent)
                if not args.status:   # the app opened on its own, after the install: nothing is installing
                    self.reply(200, json.dumps({'status': None, 'done': None, 'installing': False}).encode())
                    return
                try:
                    status = Path(args.status).read_text()[:250]
                except OSError:
                    status = 'Installing your system'
                step = total = None
                try:   # "N TOTAL", written by install.sh's step() next to the status file
                    n, t = Path(args.status).with_name('progress').read_text()[:20].split()
                    step, total = max(0, min(int(n), int(t))), max(1, int(t))
                except (OSError, ValueError):
                    pass
                self.reply(200, json.dumps({'status': status, 'step': step, 'total': total, 'done': self.done(),
                                            'installing': True}).encode())
            elif url.path == '/api/botfather-qr.svg':   # the same, for the phone
                sys.path.insert(0, str(here))
                import qr
                self.reply(200, qr.svg('https://t.me/BotFather').encode(), 'image/svg+xml')
            elif url.path == '/api/telegram-qr.svg':
                done = self.done() or {'telegram': info.get('telegram')}
                if done and done['telegram']:
                    sys.path.insert(0, str(here))
                    import qr  # next to this file, no packages
                    self.reply(200, qr.svg('https://t.me/' + done['telegram']).encode(), 'image/svg+xml')
                else:
                    self.reply(404)
            else:
                self.reply(404)

        def do_POST(self):
            nonlocal last_activity
            if not self.authorized() or self.headers.get('Origin') != 'http://' + host:
                self.reply(403)
                return
            if self.path not in ('/api/answers', '/api/open', '/api/state', '/api/chat', '/api/telegram', '/api/embeddings-key', '/api/google/connect'):
                self.reply(404)
                return
            try:
                size = int(self.headers.get('Content-Length', '0'))
                if not 0 < size <= 8192 or self.headers.get('Content-Type') != 'application/json' or self.headers.get('Transfer-Encoding'):
                    self.reply(400)
                    return
                body = json.loads(self.rfile.read(size))
                last_activity = time.monotonic()
                if self.path == '/api/open':
                    done = self.done() or {'telegram': info.get('telegram')}
                    target = body.get('to') if isinstance(body, dict) else None
                    ok = open_for_user(target, done)
                    self.reply(200 if ok else 409, json.dumps({'opened': ok}).encode())
                    return
                if self.path == '/api/telegram':
                    code, out = telegram.step(body if isinstance(body, dict) else {})
                    self.reply(code, json.dumps(out).encode())
                    return
                if self.path == '/api/google/connect':
                    code, out = google.connect(email=body.get('email') if isinstance(body, dict) else None,
                                               write=isinstance(body, dict) and body.get('write') is True)
                    if code == 200:
                        last_connected[0] = 0.0   # the next /api/system looks again
                    self.reply(code, json.dumps(out).encode())
                    return
                if self.path == '/api/embeddings-key':
                    code, out = embkey.give(body if isinstance(body, dict) else {})
                    self.reply(code, json.dumps(out).encode())
                    return
                if self.path == '/api/state':
                    st = read_state(state_path)
                    st.update(validate_state(body))
                    atomic_json(state_path, read_state_dict(st))
                    self.reply(200, json.dumps(read_state(state_path)).encode())
                    return
                if self.path == '/api/chat':
                    try:
                        chats.send(body.get('agent') if isinstance(body, dict) else None,
                                   body.get('text') if isinstance(body, dict) else None)
                    except ValueError as e:
                        msg = {'busy': 'Still answering your last message.', 'chat off': 'Chat is not available yet: OpenClaw is not installed.'}.get(str(e), 'Message not sent.')
                        self.reply(409, json.dumps({'error': msg}).encode())
                        return
                    self.reply(200, b'{"sent":true}')
                    return
                data = validate(body)
                saved = read_answers(answers_path)
                saved.update(data)
                atomic_json(answers_path, saved)
                self.reply(200, b'{"saved":true}')
            except (ValueError, UnicodeError, AttributeError):
                self.reply(400, b'{"error":"Please check your answers. Only the offered fields are accepted; no credentials."}')
            except OSError:
                self.reply(500, b'{"error":"Could not save. Your agent can ask these questions in chat."}')

    class Server(ThreadingHTTPServer):
        daemon_threads = True

    server = Server(('127.0.0.1', 0), Handler)
    host = '127.0.0.1:' + str(server.server_port)
    atomic_json(Path(args.ready), {'url': 'http://' + host + '/?token=' + token})
    signal.signal(signal.SIGHUP, signal.SIG_IGN)  # closing Terminal must not close the end screen; --parent covers aborts
    threading.Thread(target=server.serve_forever, kwargs={'poll_interval': .5}, daemon=True).start()
    done_at = None
    try:
        while args.persistent or time.monotonic() - last_activity < args.idle_timeout:
            time.sleep(.5)
            if done_at is None and args.done and read_done(args.done):
                done_at = time.monotonic()
            if done_at is not None and not args.persistent:
                if time.monotonic() - done_at > AFTER_DONE:
                    break
            elif args.parent:
                try:
                    os.kill(args.parent, 0)
                except ProcessLookupError:
                    break
    finally:
        server.shutdown()
        server.server_close()


def read_state_dict(st):
    return {'film_seen': bool(st.get('film_seen')), 'met': [a for a in AGENTS if a in st.get('met', [])],
            'onboarded': bool(st.get('onboarded')), 'done': list(st.get('done') or [])[:20]}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workflows', metavar='ANSWERS', help='print validated workflow IDs, never shell code')
    parser.add_argument('--page', help='the journey film (install/onboarding/journey/index.html)')
    parser.add_argument('--app-page', help='the team onboarding and dashboard (default: app/app.html next to this file)')
    parser.add_argument('--ready')
    parser.add_argument('--status')
    parser.add_argument('--embeddings-handoff', help='where the memory key from the window goes (default: next to --status)')
    parser.add_argument('--telegram-handoff', help="where the Telegram setup from the window goes (default: next to --status)")
    parser.add_argument('--done', help="the installer's result file, written at the end (install.sh)")
    parser.add_argument('--answers', default='~/.config/alta/onboarding.json')
    parser.add_argument('--state', default='~/.config/alta/app.json', help="the app's progress: film seen, agents met")
    parser.add_argument('--chats', default='~/.local/share/alta/app/chats.json', help="the app's chat history (0600)")
    parser.add_argument('--chat', choices=('openclaw', 'demo', 'off'), help='how chat replies are made (default: openclaw when installed)')
    parser.add_argument('--idle-timeout', type=float, default=1800)
    parser.add_argument('--persistent', action='store_true', help='Alta.app on its own: run until --parent exits, no idle timeout')
    parser.add_argument('--parent', type=int)
    args = parser.parse_args()
    if args.workflows:
        print(workflows(read_answers(args.workflows)))
    elif args.page and args.ready:
        serve(args)
    else:
        parser.error('--page and --ready are required')
