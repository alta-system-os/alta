"""Stub of Google's OAuth and API endpoints for selftest.sh (loopback only). Logs requests to <dir>/log.jsonl."""
import base64, json, sys, urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer
D = sys.argv[1]
ID = base64.urlsafe_b64encode(json.dumps({"email": "owner@example.com"}).encode()).decode().rstrip("=")
def b64(s): return base64.urlsafe_b64encode(s.encode()).decode()
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def out(self, code, obj, loc=None):
        b = json.dumps(obj).encode()
        self.send_response(code)
        if loc: self.send_header("Location", loc)
        self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers()
        self.wfile.write(b)
    def log(self, body=None):
        with open(D + "/log.jsonl", "a") as f: f.write(json.dumps({"m": self.command, "p": self.path, "auth": self.headers.get("Authorization"), "body": body}) + "\n")
    def do_GET(self):
        u = urllib.parse.urlparse(self.path); q = urllib.parse.parse_qs(u.query); self.log()
        if u.path == "/auth":
            ok = all(k in q for k in ("code_challenge", "state", "redirect_uri")) and q["code_challenge_method"] == ["S256"]
            return self.out(302, {}, q["redirect_uri"][0] + "?" + urllib.parse.urlencode({"code": "C0DE" if ok else "", "state": q["state"][0]}))
        if self.headers.get("Authorization") != "Bearer AT1": return self.out(401, {"error": {"message": "bad token"}})
        if u.path == "/gmail/v1/users/me/profile":
            import os
            if os.path.exists(D + "/gmail_off"): return self.out(403, {"error": {"message": "Gmail API has not been used in project 1 before or it is disabled."}})
            return self.out(200, {"emailAddress": "owner@example.com"})
        if u.path == "/gmail/v1/users/me/messages":
            return self.out(200, {"messages": [{"id": "m1abcdef"}]})
        if u.path == "/gmail/v1/users/me/messages/m1abcdef":
            return self.out(200, {"id": "m1abcdef", "threadId": "t1", "snippet": "Lunch &amp; plans", "labelIds": ["UNREAD"],
                "payload": {"headers": [{"name": "From", "value": "Alice <alice@example.com>"}, {"name": "Subject", "value": "Lunch"},
                {"name": "Message-ID", "value": "<x@y>"}], "mimeType": "multipart/alternative",
                "parts": [{"mimeType": "text/plain", "body": {"data": b64("Hello owner")}}]}})
        if u.path == "/calendar/v3/users/me/calendarList":
            return self.out(200, {"items": [{"id": "owner@example.com", "primary": True, "summary": "owner"},
                {"id": "fam#x@group.calendar.google.com", "summary": "Family"}, {"id": "hid", "summary": "H", "selected": False}]})
        if u.path == "/calendar/v3/calendars/fam%23x%40group.calendar.google.com/events":
            return self.out(200, {"items": [{"id": "e0", "summary": "School run", "start": {"dateTime": "2026-12-02T08:00:00+01:00"}, "end": {"dateTime": "2026-12-02T08:30:00+01:00"}}]})
        if u.path == "/calendar/v3/calendars/hid/events": return self.out(500, {})
        if u.path in ("/calendar/v3/calendars/primary/events", "/calendar/v3/calendars/owner%40example.com/events"):
            return self.out(200, {"items": [{"id": "e1", "summary": "Standup", "start": {"dateTime": "2026-12-02T09:00:00+01:00"}, "end": {"dateTime": "2026-12-02T09:15:00+01:00"}}]})
        self.out(404, {})
    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0)); raw = self.rfile.read(n).decode()
        body = dict(urllib.parse.parse_qsl(raw)) if "urlencoded" in self.headers.get("Content-Type", "") else json.loads(raw or "{}")
        self.log(body)
        if self.path == "/token":
            if body.get("grant_type") == "authorization_code" and body.get("code") == "C0DE" and len(body.get("code_verifier", "")) >= 43:
                return self.out(200, {"access_token": "AT1", "expires_in": 3600, "refresh_token": "1//RT-stub_token",
                    "scope": "openid email https://www.googleapis.com/auth/gmail.readonly https://www.googleapis.com/auth/calendar.readonly",
                    "id_token": "h." + ID + ".s"})
            if body.get("grant_type") == "refresh_token":
                import os
                if os.path.exists(D + "/revoked"): return self.out(400, {"error": "invalid_grant"})
                if body.get("refresh_token") == "1//RT-stub_token": return self.out(200, {"access_token": "AT1", "expires_in": 3600})
            return self.out(400, {"error": "invalid_request"})
        if self.path == "/revoke": return self.out(200, {})
        if self.headers.get("Authorization") != "Bearer AT1": return self.out(401, {})
        if self.path == "/gmail/v1/users/me/drafts": return self.out(200, {"id": "d1"})
        if self.path.startswith("/calendar/v3/calendars/primary/events"): return self.out(200, {"id": "e2", "htmlLink": "https://cal/e2"})
        self.out(404, {})
s = HTTPServer(("127.0.0.1", 0), H)
open(D + "/port", "w").write(str(s.server_port))
s.serve_forever()
