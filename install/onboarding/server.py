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
import signal
import subprocess
import sys
import tempfile
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlsplit, parse_qs

CHOICES = {'telegram': ('yes', 'later'), 'briefing': ('yes', 'no'),
           'tablet': ('remarkable', 'ipad', 'none'), 'import_ai': ('yes', 'no'),
           'model': ('local', 'claude', 'codex')}
# Same keys and limits as the journey page (install/onboarding/journey/index.html) and install.sh --answers.
TEXT = {'daemon_name': 24, 'briefing_time': 5, 'briefing_topics': 1000, 'first_priority': 140}
VOICE = re.compile(r'/voice/(n\d{2})\.mp3')
BOT = re.compile(r'[A-Za-z0-9_]{5,32}')
AFTER_DONE = 1800  # once the install is done, the end screen stays up this long (seconds), then the server exits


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
    return {'ok': d['ok'], 'fails': fails, 'telegram': bot if isinstance(bot, str) and BOT.fullmatch(bot) else None}


def openclaw():
    extra = [os.path.expanduser(p) for p in ('~/.openclaw/bin', '~/.local/bin')] + ['/opt/homebrew/bin', '/usr/local/bin']
    return shutil.which('openclaw', path=os.pathsep.join([os.environ.get('PATH', '')] + extra))


def open_for_user(target, done):
    """Fixed commands only: Telegram's public bot page, or the OpenClaw Control UI (its token never reaches the page)."""
    if target == 'telegram' and done['telegram']:
        cmd = ['/usr/bin/open', 'https://t.me/' + done['telegram']]
    elif target == 'chat' and openclaw():
        cmd = [openclaw(), 'dashboard']
    else:
        return False
    subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return True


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


def serve(args):
    page = static_page(args.page).encode()
    token, session = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    used = False
    last_activity = time.monotonic()
    answers_path = Path(args.answers).expanduser()
    voice_dir = Path(args.page).resolve().parent / 'voice'
    # Hash the exact inline script. No remote assets, eval, frames, forms or plugins.
    script = re.search(rb'<script>(.*?)</script>', page, re.S).group(1)
    import base64
    digest = base64.b64encode(hashlib.sha256(script).digest()).decode()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *unused):
            pass  # never log the one-use URL or answers

        def setup(self):
            super().setup()
            self.connection.settimeout(3)

        def reply(self, code, body=b'', mime='application/json', headers=None):
            self.send_response(code)
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.send_header('Content-Type', mime)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Security-Policy', "default-src 'none'; script-src 'sha256-" + digest + "'; style-src 'unsafe-inline'; connect-src 'self'; media-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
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

        def do_GET(self):
            nonlocal used, last_activity
            url = urlsplit(self.path)
            supplied = parse_qs(url.query).get('token', [''])[0]
            if url.path == '/' and self.headers.get('Host') == host and not used and secrets.compare_digest(supplied, token):
                used = True
                last_activity = time.monotonic()
                self.reply(303, headers={'Location': '/welcome.html', 'Set-Cookie': 'alta_onboarding=' + session + '; HttpOnly; SameSite=Strict; Path=/'})
                return
            if not self.authorized():
                self.reply(403)
                return
            if url.path in ('/', '/welcome.html'):
                last_activity = time.monotonic()
                self.reply(200, page, 'text/html; charset=utf-8')
            elif url.path == '/api/answers':
                try:
                    self.reply(200, json.dumps(read_answers(answers_path)).encode())
                except (ValueError, OSError):
                    self.reply(409, b'{"error":"Saved answers need attention in chat."}')
            elif VOICE.fullmatch(url.path):
                # Narration only: fixed names, one directory, no traversal. Missing files: the page shows subtitles.
                try:
                    self.reply(200, (voice_dir / (VOICE.fullmatch(url.path).group(1) + '.mp3')).read_bytes(), 'audio/mpeg')
                except OSError:
                    self.reply(404)
            elif url.path == '/api/status':
                if args.parent and not args.done or args.parent and not Path(args.done).exists():
                    last_activity = time.monotonic()  # polling counts only while the installer runs (it ends; --parent)
                try:
                    status = Path(args.status).read_text()[:250] if args.status else 'Installing your system'
                except OSError:
                    status = 'Installing your system'
                done = read_done(args.done) if args.done else None
                self.reply(200, json.dumps({'status': status, 'done': done}).encode())
            elif url.path == '/api/telegram-qr.svg':
                done = read_done(args.done) if args.done else None
                if done and done['telegram']:
                    sys.path.insert(0, str(Path(__file__).resolve().parent))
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
            if self.path not in ('/api/answers', '/api/open'):
                self.reply(404)
                return
            try:
                size = int(self.headers.get('Content-Length', '0'))
                if not 0 < size <= 8192 or self.headers.get('Content-Type') != 'application/json' or self.headers.get('Transfer-Encoding'):
                    self.reply(400)
                    return
                body = json.loads(self.rfile.read(size))
                if self.path == '/api/open':
                    done = read_done(args.done) if args.done else None
                    target = body.get('to') if isinstance(body, dict) else None
                    ok = bool(done) and open_for_user(target, done)
                    self.reply(200 if ok else 409, json.dumps({'opened': ok}).encode())
                    return
                data = validate(body)
                saved = read_answers(answers_path)
                saved.update(data)
                atomic_json(answers_path, saved)
                last_activity = time.monotonic()
                self.reply(200, b'{"saved":true}')
            except (ValueError, UnicodeError):
                self.reply(400, b'{"error":"Please check your answers. Only the offered fields are accepted; no credentials."}')
            except OSError:
                self.reply(500, b'{"error":"Could not save. Your agent can ask these questions in chat."}')

    server = HTTPServer(('127.0.0.1', 0), Handler)
    host = '127.0.0.1:' + str(server.server_port)
    server.timeout = .5
    atomic_json(Path(args.ready), {'url': 'http://' + host + '/?token=' + token})
    signal.signal(signal.SIGHUP, signal.SIG_IGN)  # closing Terminal must not close the end screen; --parent covers aborts
    done_at = None
    try:
        while time.monotonic() - last_activity < args.idle_timeout:
            if done_at is None and args.done and read_done(args.done):
                done_at = time.monotonic()
            if done_at is not None:
                if time.monotonic() - done_at > AFTER_DONE:
                    break
            elif args.parent:
                try:
                    os.kill(args.parent, 0)
                except ProcessLookupError:
                    break
            server.handle_request()
    finally:
        server.server_close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workflows', metavar='ANSWERS', help='print validated workflow IDs, never shell code')
    parser.add_argument('--page')
    parser.add_argument('--ready')
    parser.add_argument('--status')
    parser.add_argument('--done', help="the installer's result file, written at the end (install.sh)")
    parser.add_argument('--answers', default='~/.config/alta/onboarding.json')
    parser.add_argument('--idle-timeout', type=float, default=1800)
    parser.add_argument('--parent', type=int)
    args = parser.parse_args()
    if args.workflows:
        print(workflows(read_answers(args.workflows)))
    elif args.page and args.ready:
        serve(args)
    else:
        parser.error('--page and --ready are required')
