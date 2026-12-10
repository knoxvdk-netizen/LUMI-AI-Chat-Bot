"""
Talk to Lumi.
    pythonw lumi_app.pyw     -> the desktop app (recommended)
    python chat.py           -> chat in the terminal
    python chat.py --web     -> chat in your browser (http://localhost:8000)

Security (see also the README):
  * The model is loaded with weights_only=True, so a tampered .pt file can't
    run code (plain pickle can).
  * Fingerprint (SHA-256): Lumi refuses a model file that has been changed.
  * Input is cleaned and limited to MAX_INPUT characters.
  * Web mode only listens on this computer and blocks other websites
    (Host check, secret token per session, strict security headers, limits).
"""
import argparse
import datetime
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
import unicodedata
from http.server import BaseHTTPRequestHandler, HTTPServer

import torch
import torch.nn.functional as F

import data
import files
from model import MiniGPT, Tokenizer

HERE = os.path.dirname(os.path.abspath(__file__))
MAX_INPUT = 500        # max characters per message
MAX_ANSWER = 300       # max characters per answer
MIN_P = 0.2            # see _sample: how picky Lumi is when choosing a character

EMPTY = "Your message was empty. Type something!"
FALLBACK = "Good question, but I haven't learned that. Type help to see what I do know!"
VERDICTS = tuple(data.JUDGE_RIGHT + data.JUDGE_WRONG + data.JUDGE_IDK)


class ModelError(Exception):
    pass


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def clean_input(text: str) -> str:
    """Normalize Unicode, remove invisible/control characters and cut long input."""
    text = unicodedata.normalize("NFC", str(text))
    text = "".join(c if c.isprintable() else " " for c in text)
    return " ".join(text.split())[:MAX_INPUT]


class Lumi:
    def __init__(self, path=None, temperature=1.0):
        path = path or os.path.join(HERE, "lumi.pt")
        if not os.path.isfile(path):
            raise ModelError(f"Model file not found: {os.path.basename(path)}. Train one first with train.py.")
        hash_file = path + ".sha256"
        if not os.path.isfile(hash_file):
            raise ModelError("The model's fingerprint (.sha256) is missing, so the model can't be checked.")
        with open(hash_file) as f:
            expected = f.read().strip()
        if not hmac.compare_digest(sha256_of(path), expected):
            raise ModelError("The model file has been changed since it was trained. Lumi won't load it.")

        device = "cuda" if torch.cuda.is_available() else "cpu"
        ckpt = torch.load(path, map_location=device, weights_only=True)
        cfg = ckpt["config"]
        if not (0 < cfg["layers"] <= 48 and 0 < cfg["dim"] <= 4096 and 0 < cfg["block_size"] <= 8192):
            raise ModelError("Unexpected model settings.")
        # models made before the English version (like the experimental free model) are Dutch
        # and were trained with "Jij: " (Dutch for "You: ")
        self.user_tag = ckpt.get("user_tag") or (data.USER_TAG if ckpt.get("lang") == "en" else "Jij: ")
        self.bot_tag = data.BOT_TAG
        self.tok = Tokenizer(ckpt["chars"])
        self.model = MiniGPT(**cfg).to(device).eval()
        self.model.load_state_dict(ckpt["model"])
        self.device, self.temperature = device, temperature
        self.history = ""
        self.file = None       # analysis of the last uploaded file (files.py)
        self.file_turn = ""    # the upload turn, which always stays in Lumi's memory
        self.verified = True
        self.n_params = self.model.num_params()
        self._lock = threading.Lock()

    def reset(self):
        self.history = ""
        self.file, self.file_turn = None, ""

    def upload(self, info):
        """Give Lumi a file (analysis from files.py). Streams Lumi's reaction."""
        self.file = info
        yield from self.stream_reply(files.marker(info))

    def _prompt(self, message):
        prompt = self.history + self.user_tag + message + "\n" + self.bot_tag
        # the model can only look back block_size characters: the oldest turns drop off
        budget = self.model.block_size - 120
        if len(prompt) > budget:
            pin = self.file_turn if self.file_turn and self.file_turn not in prompt[-budget:] else ""
            cut = prompt[-(budget - len(pin)):]
            prompt = cut[cut.find(self.user_tag):] if self.user_tag in cut else cut
            prompt = pin + prompt  # the upload turn always stays 'pinned'
        return prompt

    @torch.no_grad()
    def stream_reply(self, message: str):
        """Yields the answer piece by piece, so the app can show it live."""
        message = clean_input(message)
        if not message:
            yield EMPTY
            return
        with self._lock:
            prefix = riddle_judge(self.history, message)
            base = self._prompt(message)
            raw = []
            if prefix:  # the riddle tool already decided the verdict; Lumi writes the rest
                yield prefix
                raw.append(prefix)
                chars = self._sample(base + prefix)
            else:
                # No riddle open? Then Lumi may not give a riddle verdict either.
                # We look at the start of the answer and try again if it is one.
                chars = None
                for _ in range(4):
                    attempt = self._sample(base)
                    head = []
                    for ch in attempt:
                        head.append(ch)
                        if len(head) >= 28:
                            break
                    if not "".join(head).startswith(VERDICTS):
                        chars = _chain(head, attempt)
                        break
                if chars is None:
                    chars = iter(FALLBACK)
            buf = ""
            for ch in chars:
                raw.append(ch)
                buf += ch
                if "{" in buf and "}" not in buf:  # only show tool tags like {time} once complete
                    continue
                yield fill_tools(buf, self.file)
                buf = ""
            if buf:
                yield fill_tools(buf, self.file)
            turn_text = "".join(raw).strip()
            self.history = base + turn_text + "\n"  # the history keeps the {tool} tags
            if message.startswith("(file: "):
                self.file_turn = self.user_tag + message + "\n" + self.bot_tag + turn_text + "\n"

    def _sample(self, prompt):
        """Generates character by character, until a new line or MAX_ANSWER characters."""
        ids = torch.tensor([self.tok.encode(prompt)], device=self.device)
        nl = self.tok.stoi["\n"]
        for _ in range(MAX_ANSWER):
            logits, _ = self.model(ids[:, -self.model.block_size:])
            logits = logits[:, -1, :]
            if self.temperature <= 0:
                nxt = logits.argmax(-1, keepdim=True)
            else:
                # min-p sampling: only characters at least MIN_P times as likely as the
                # best one may be picked. Certain (sums, facts) = fixed answer;
                # several good options (jokes, riddles) = variety.
                probs = F.softmax(logits / self.temperature, -1)
                probs = probs * (probs >= MIN_P * probs.max(-1, keepdim=True).values)
                nxt = torch.multinomial(probs / probs.sum(-1, keepdim=True), 1)
            if nxt.item() == nl:
                return
            ids = torch.cat([ids, nxt], dim=1)
            yield self.tok.decode([nxt.item()])

    def reply(self, message: str) -> str:
        return "".join(self.stream_reply(message)).strip()


def _chain(head, rest):
    yield from head
    yield from rest


def _norm(s):
    return " ".join("".join(c if c.isalnum() else " " for c in s.lower()).split())


def riddle_judge(history: str, message: str) -> str:
    """Tool for the riddle game. A small model can't reliably judge whether a guess
    is right, so this code does: if Lumi just asked a riddle, we check whether your
    answer contains one of the right keywords. The verdict becomes the start of
    Lumi's answer; the model then writes the solution itself."""
    bot_lines = [l for l in history.split("\n") if l.startswith(data.BOT_TAG)]
    if not bot_lines:
        return ""
    last = _norm(bot_lines[-1])
    riddle = next((r for r in data.RIDDLES if any(_norm(v) in last for v in r[0])), None)
    if not riddle or not any(_norm(e) in last for e in data.RIDDLE_END):
        return ""
    guess = _norm(message)
    words = set(guess.split())
    if any(_norm(p) in guess for p in data.IDK):
        return data.JUDGE_IDK[0] + " "
    if any((kw in words) if " " not in kw else (kw in guess) for kw in map(_norm, riddle[2])):
        return data.JUDGE_RIGHT[0] + " "
    if len(words) <= 6:  # short message = probably a guess
        return data.JUDGE_WRONG[0] + " "
    return ""  # long message: the user is talking about something else


DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December"]


def fill_tools(text: str, file_info=None) -> str:
    """Lumi has no clock and can't really read files: it writes {time}, {date},
    {words}, {color}, {find:dragon} etc. and we fill in the real value. That's
    how 'tools' work in big AIs too, just smaller."""
    now = datetime.datetime.now()
    date = f"{DAYS[now.weekday()]}, {MONTHS[now.month - 1]} {now.day}, {now.year}"
    text = text.replace("{time}", now.strftime("%H:%M")).replace("{date}", date)
    if "{" in text:
        text = files.fill_file_tags(text, file_info)
    return text


# =============================================================== web mode
PAGE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Lumi</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style nonce="__NONCE__">
*{box-sizing:border-box}body{margin:0;font-family:system-ui,sans-serif;background:#14161c;color:#e8e8ee;
display:flex;flex-direction:column;height:100vh}
header{padding:14px 20px;border-bottom:1px solid #262a35;display:flex;align-items:center;gap:10px}
header b{font-size:18px}header span{color:#8a8fa0;font-size:13px}
.dot{width:12px;height:12px;border-radius:50%;background:#f5c542;box-shadow:0 0 12px #f5c542}
#log{flex:1;overflow-y:auto;padding:20px;display:flex;flex-direction:column;gap:10px;max-width:760px;width:100%;margin:0 auto}
.m{padding:10px 14px;border-radius:14px;max-width:80%;line-height:1.4;white-space:pre-wrap}
.u{align-self:flex-end;background:#3a5bd9}.b{align-self:flex-start;background:#232733}
form{display:flex;gap:8px;padding:14px;max-width:760px;width:100%;margin:0 auto}
input{flex:1;padding:12px 14px;border-radius:12px;border:1px solid #333848;background:#1c1f28;color:inherit;font-size:15px}
button{padding:0 18px;border-radius:12px;border:0;background:#f5c542;color:#14161c;font-weight:600;cursor:pointer}
#reset{background:#2b2f3c;color:#e8e8ee}
</style></head><body>
<header><div class="dot"></div><b>Lumi</b><span>mini-AI, trained from scratch on your own PC</span></header>
<div id="log"><div class="m b">Hi! I'm Lumi. Ask me something, for example: what is 23 plus 15?</div></div>
<form id="f"><input id="i" autocomplete="off" maxlength="__MAX__" placeholder="Type a message..." autofocus>
<button>Send</button><button type="button" id="reset">New</button></form>
<script nonce="__NONCE__">
const TOKEN='__TOKEN__';
const log=document.getElementById('log'),inp=document.getElementById('i');
function add(t,c){const d=document.createElement('div');d.className='m '+c;d.textContent=t;log.appendChild(d);log.scrollTop=1e9;return d}
async function post(path,obj){const r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json','X-Lumi-Token':TOKEN},body:JSON.stringify(obj||{})});
if(!r.ok)throw new Error(r.status);return r.json()}
document.getElementById('f').onsubmit=async e=>{e.preventDefault();const t=inp.value.trim();if(!t)return;inp.value='';
add(t,'u');const d=add('...','b');
try{d.textContent=(await post('/chat',{message:t})).reply}catch(err){d.textContent='Something went wrong ('+err.message+').'}};
document.getElementById('reset').onclick=async()=>{await post('/reset');log.innerHTML='';add('New chat! How can I help?','b')};
</script></body></html>"""


def serve(lumi, port):
    token = secrets.token_urlsafe(32)       # new secret every start
    allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    hits = []                                # timestamps for the rate limit

    class Handler(BaseHTTPRequestHandler):
        server_version = "Lumi"
        sys_version = ""

        def _send(self, code, body, ctype, nonce=None):
            data = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Cross-Origin-Opener-Policy", "same-origin")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            csp = "default-src 'none'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
            if nonce:
                csp += f"; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'"
            self.send_header("Content-Security-Policy", csp)
            self.end_headers()
            self.wfile.write(data)

        def _error(self, code, msg):
            self._send(code, json.dumps({"error": msg}), "application/json")

        def _host_ok(self):
            # protects against 'DNS rebinding': another website pretending to be localhost
            return self.headers.get("Host", "") in allowed_hosts

        def do_GET(self):
            if not self._host_ok():
                return self._error(403, "forbidden")
            if self.path != "/":
                return self._error(404, "not found")
            nonce = secrets.token_urlsafe(16)
            page = (PAGE.replace("__NONCE__", nonce).replace("__TOKEN__", token)
                        .replace("__MAX__", str(MAX_INPUT)))
            self._send(200, page, "text/html; charset=utf-8", nonce)

        def do_POST(self):
            if not self._host_ok():
                return self._error(403, "forbidden")
            # only our own page knows the token (other sites can't read it)
            if not hmac.compare_digest(self.headers.get("X-Lumi-Token", ""), token):
                return self._error(403, "forbidden")
            origin = self.headers.get("Origin")
            if origin and origin.split("//", 1)[-1] not in allowed_hosts:
                return self._error(403, "forbidden")
            if not self.headers.get("Content-Type", "").startswith("application/json"):
                return self._error(415, "JSON only")
            now = time.time()
            hits[:] = [t for t in hits if now - t < 10]
            if len(hits) >= 30:
                return self._error(429, "slow down")
            hits.append(now)
            try:
                n = int(self.headers.get("Content-Length", 0))
            except ValueError:
                return self._error(400, "invalid request")
            if n > 4096:
                return self._error(413, "message too large")
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
                if not isinstance(body, dict):
                    raise ValueError
            except ValueError:
                return self._error(400, "invalid JSON")
            if self.path == "/reset":
                lumi.reset()
                return self._send(200, "{}", "application/json")
            if self.path == "/chat":
                msg = body.get("message", "")
                if not isinstance(msg, str):
                    return self._error(400, "invalid message")
                try:
                    reply = lumi.reply(msg)
                except Exception:
                    return self._error(500, "internal error")  # leak no details
                return self._send(200, json.dumps({"reply": reply}), "application/json")
            self._error(404, "not found")

        def log_message(self, *a):
            pass

    print(f"Lumi is running at http://localhost:{port}  (only reachable from this PC, Ctrl+C to stop)")
    HTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--web", action="store_true")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--temp", type=float, default=1.0, help="0 = always the most likely answer")
    ap.add_argument("--model", default=None)
    a = ap.parse_args()
    try:
        lumi = Lumi(a.model, a.temp)
    except ModelError as e:
        raise SystemExit(f"Error: {e}")
    if a.web:
        serve(lumi, a.port)
    else:
        print("Talk to Lumi! Type 'new' for a new chat, 'stop' to quit.\n")
        while True:
            try:
                msg = input(lumi.user_tag)
            except (EOFError, KeyboardInterrupt):
                break
            if msg.strip().lower() == "stop":
                break
            if msg.strip().lower() == "new":
                lumi.reset(); print("(new chat)\n"); continue
            print("Lumi: ", end="", flush=True)
            for part in lumi.stream_reply(msg):
                print(part, end="", flush=True)
            print("\n")
