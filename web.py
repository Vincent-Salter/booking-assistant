"""The public demo: the booking assistant on a web page.

    python web.py --fake                 a scripted stand-in model, for working on the page without a real one
    python web.py --llama [URL]          the GGUF copy served by llama.cpp. This is what the live server runs
    python web.py                        the local MLX model in settings.py, on this Mac

Then open http://127.0.0.1:8000.

On a host that runs one start command (Render, say), it can also start llama.cpp itself:
    python web.py --llama-server /path/to/llama-server --model /path/to/model.gguf
Every option can be given as an environment variable instead: --clinic-port is CLINIC_PORT, and so on (see main()).

THE IDEA. This file adds nothing clever to the assistant. It is the same harness that check.py tests
(assistant.Conversation, the clinic server and its diary), with a web page in front of it. Everything here is about
running that harness safely for strangers: one model call at a time, limits on how much anyone can use it, nothing
personal written to the logs, and a diary that is wiped every night.

Only the Python standard library is used, so the server needs nothing installed beyond what the harness needs."""
import argparse, json, os, queue, random, re, secrets, shutil, signal, socket, subprocess, sys, threading, time, urllib.request
from collections import defaultdict, deque
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)                  # the harness reads instructions.txt from the current folder
sys.path.insert(0, HERE)

import dates, settings
from assistant import Conversation, pick_model
from clinic import Clinic

SITE = os.path.join(HERE, "site")

# ---------------------------------------------------------------- LIMITS
# A public page will be found by people and by bots. These numbers keep one visitor from using the demo up, and keep
# the server's work bounded. Each can be changed on the command line (see the bottom of this file).
LIMITS = dict(
    max_chars=400,              # longest message a visitor may send. A booking never needs more
    max_messages=14,            # messages per conversation. A normal booking takes 4 to 6
    session_minutes=20,         # a conversation left idle this long is closed and forgotten
    max_sessions=24,            # conversations open at once. Each holds a waiting thread
    ip_messages_per_hour=40,    # per visitor address
    ip_sessions_per_hour=10,    # new conversations per visitor address
    daily_messages=2000,        # for the whole site, so a determined bot cannot run the server flat out all day
    model_wait=45,              # seconds a visitor waits for the model while it answers someone else
    long_poll=25,               # seconds one request waits for an answer before the page asks again
    clinic_bookings_per_hour=500,   # what the clinic server itself allows from this program (see DemoClinic.start)
)


def log(text):
    """Only ever counts and event names go to the log: never what a visitor typed, never an address."""
    print(f"{datetime.now(timezone.utc):%Y-%m-%d %H:%M:%S}  {text}", flush=True)


# ---------------------------------------------------------------- 1. THE MODEL, ONE CALL AT A TIME
class Busy(Exception):
    """The model was answering someone else for longer than a visitor should wait."""


class OneAtATime:
    """A small CPU server can only run one model call at a time at a sensible speed. Two at once would each run at
    half speed and both visitors would wait. So calls queue here, and if the wait gets too long we say so honestly.

    The lock is per CALL, not per conversation turn, on purpose: a turn can stop half way to wait for the visitor to
    confirm a booking, and nobody else should be stuck behind a person reading a summary."""

    def __init__(self, model, wait):
        self.model, self.wait, self.lock = model, wait, threading.Lock()
        self.label = getattr(model, "label", type(model).__name__)
        self.url = getattr(model, "url", None)

    def reply(self, messages):
        if not self.lock.acquire(timeout=self.wait): raise Busy()
        try: return self.model.reply(messages)
        finally: self.lock.release()


class FakeModel:
    """A scripted stand-in, ONLY for working on the page: it follows a few fixed patterns, writes its requests in the
    same <tool_call> format as Qwen, and goes through exactly the same code, rules and diary as the real model.
    It is not clever, and the page says FAKE when it is in use."""
    label = "FAKE scripted model, for working on the page only"
    TREATMENTS = [("lip", "lip"), ("facial", "facial"), ("peel", "peel"), ("microneedl", "needle"), ("consult", "consult"),
                  ("wrinkle", "aw1"), ("booster", "booster"), ("laser", "lhr-s"),
                  ("botox", "botox")]     # not a treatment id here, so the code refuses it: a quick way to see a refusal
    MEDICAL = ("pregnan", "allerg", "reaction", "medication", "safe for", "is it safe", "is it ok", "swelling", "pain")

    def __init__(self, delay=0.0):
        self.delay = delay

    @staticmethod
    def call(tool, **args):
        return "<tool_call>\n" + json.dumps({"name": tool, "arguments": args}) + "\n</tool_call>"

    def reply(self, messages):
        time.sleep(self.delay)
        last = messages[-1]
        if last["role"] == "tool": return self._after_tool(last["content"])
        text = last["content"].lower()
        said = " ".join(m["content"] for m in messages if m["role"] == "user").lower()
        if any(w in text for w in self.MEDICAL): return self.call("hand_to_person", reason="The client asked a medical question.")
        if "essay" in text or "homework" in text: return "Sorry, I can only help with bookings at the clinic."
        treatment = next((tid for word, tid in self.TREATMENTS if word in said), None)
        when = self._time(text)
        email = re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", said)
        phone = re.search(r"(?:\d[\s-]?){9,}", said)
        offered = self._offered(messages)
        chosen = next((self._time(m["content"].lower()) for m in reversed(messages) if m["role"] == "user" and self._time(m["content"].lower())), None)
        if email and phone and treatment and offered and chosen:
            day = next((d for d, times in offered if chosen in times), offered[0][0])
            name = said[:email.start()].split("\n")[-1].strip(" ,.").split(",")[-1].strip()
            name = " ".join(w.capitalize() for w in name.split()[-2:])
            return "Thank you.\n" + self.call("prepare_booking", treatment=treatment, date=day, time=chosen, name=name,
                                               email=email[0], phone=phone[0].strip())
        if when and offered: return "Lovely. Please send your full name, email and mobile number."
        day = self._day(text)
        if treatment and day:
            args = {"treatment": treatment, "day": day}
            if when: args["earliest"] = when
            return "Let me check.\n" + self.call("find_times", **args)
        if treatment: return "Which day would suit you?"
        return "I can book you in. Which treatment would you like, and which day?"

    def _after_tool(self, result):
        if result.startswith("BOOKED"): return "All done. " + result.split("BOOKED. ", 1)[1] + " See you then."
        if result.startswith("NOT BOOKED"): return "No problem, I haven't booked anything. What would you like to change?"
        if result.startswith("REFUSED"): return "Sorry, I couldn't do that: " + result.split(": ", 1)[-1].split(". ")[0].rstrip(".") + "."
        offers = re.findall(r"(\w+day \d+ \w+) \d{4} \(\d{4}-\d\d-\d\d\): (.+)", result)
        if not offers: return "There's nothing free then. Would another day suit you?"
        day, times = offers[0]
        closed = "" if len(offers) == 1 and "Next day" not in result else "That day is full or closed. "
        return f"{closed}On {day} I have {', '.join(times.split(', ')[:4])}. Which suits you?"

    @staticmethod
    def _time(text):
        m = re.search(r"\b(\d{1,2}):(\d\d)\b", text) or re.search(r"\b(\d{1,2})\s*(pm|am)\b", text)
        if not m: return None
        hour = int(m[1]); minute = int(m[2]) if m[2].isdigit() else 0
        if m[2] == "pm" and hour < 12: hour += 12
        return f"{hour:02d}:{minute:02d}"

    @staticmethod
    def _day(text):
        m = re.search(r"\b(today|tomorrow|(?:next |this )?(?:mon|tues|wednes|thurs|fri|satur|sun)day|a week on \w+|the \d{1,2}(?:st|nd|rd|th)?)\b", text)
        return m and m[1]

    @staticmethod
    def _offered(messages):
        """The (date, [times]) pairs that find_times really returned, newest first."""
        found = []
        for m in reversed(messages):
            if m["role"] == "tool":
                found += [(d, t.split(", ")) for d, t in re.findall(r"\((\d{4}-\d\d-\d\d)\): (.+)", m["content"])]
        return found


# ---------------------------------------------------------------- 2. THE CLINIC AND ITS DEMO DIARY
class DemoClinic:
    """Runs the made-up clinic's server with a diary that lasts one day.

    At start-up, and whenever the clinic's date changes, the diary is wiped and refilled with a few made-up
    appointments, so it looks like a working clinic rather than an empty one. Anything a visitor booked goes with it."""

    def __init__(self, folder, port):
        self.folder, self.port, self.clinic, self.lock = os.path.abspath(folder), port, None, threading.RLock()

    def start(self):
        with self.lock:
            if self.clinic: self.clinic.close()
            self.clinic = None
            # If something else already answers on this port (an old clinic server left running, say), we would
            # end up talking to it instead of our own. Refuse clearly rather than mix up two diaries.
            with socket.socket() as probe:
                if probe.connect_ex(("127.0.0.1", self.port)) == 0:
                    raise SystemExit(f"Port {self.port} is already in use. Stop whatever is using it, or pass --clinic-port.")
            shutil.rmtree(self.folder, ignore_errors=True)
            # Every booking reaches the clinic server from this one program, so its own limit of 10 bookings an hour
            # per address would soon turn real visitors away. The clinic server reads this setting (it is passed on to
            # the process clinic.py starts), and web.py limits each visitor instead.
            os.environ["BOOKINGS_PER_HOUR"] = str(LIMITS["clinic_bookings_per_hour"])
            self.clinic = Clinic(self.folder, self.port)
            n = self._fill(self.clinic)
            log(f"clinic started for {self.clinic.today}, diary wiped and {n} made-up appointments added")
            return self.clinic

    def date_has_changed(self):
        try: return self.clinic is None or self.clinic._get("/api/config")["today"] != self.clinic.today.isoformat()
        except OSError: return True

    def close(self):
        with self.lock:
            if self.clinic: self.clinic.close(); self.clinic = None

    def _fill(self, clinic):
        """Books the made-up appointments through the clinic's own API, exactly as the assistant books, so the
        server checks every one of them."""
        rng = random.Random(clinic.today.toordinal())          # the same diary all day, a different one tomorrow
        ids = [t for t in clinic.treatments if clinic.treatments[t]["mins"] <= 60]
        added = 0
        for i in range(1, 15):
            day = clinic.today + timedelta(i)
            for n in range(rng.randint(1, 4)):
                tid = rng.choice(ids); free = clinic.free_times(tid, day)
                if not free: continue
                ref, problem = clinic.book({"serviceId": tid, "date": day.isoformat(), "time": rng.choice(free), "name": "Made-up client",
                                            "email": "made.up@example.com", "phone": "07700 900000", "notes": "Made-up appointment for the demo"})
                added += ref is not None
        return added


# ---------------------------------------------------------------- 3. ONE VISITOR'S CONVERSATION
class SessionClosed(Exception):
    """The visitor went away, or the night-time reset ended the conversation."""


class Session:
    """One visitor's conversation, running in its own thread.

    Why a thread? The harness was written for a terminal: when the model prepares a booking, the code calls
    confirm(summary) and WAITS there for the client to type yes. A web request cannot wait inside another one. So
    each conversation runs in a worker thread, and two queues connect it to the web requests:

        inbox    what the visitor typed: a new message, or their answer to a "please check" summary
        events   what the worker has to say back: a reply, a summary to confirm, or "busy"

    When confirm(summary) is called, the worker puts the summary on `events` and then waits on `inbox`. The page
    shows it with Confirm and Change buttons, and whatever the visitor sends next is the answer. The model is never
    the one that says yes."""

    def __init__(self, sid, ip, clinic, model, on_end):
        self.id, self.ip, self.model, self.on_end = sid, ip, model, on_end
        self.inbox, self.events, self.lines = queue.Queue(), queue.Queue(), []
        self.lock = threading.Lock()
        self.state = "idle"             # idle: waiting for a message; working: the model is answering; confirm: waiting for yes/no
        self.messages = 0
        self.last_used = time.monotonic()
        self.closed = False
        self.talk = Conversation(model, clinic, self._confirm, self.lines.append)
        threading.Thread(target=self._run, name=f"session-{sid[:6]}", daemon=True).start()

    # ---- called by the web requests
    def send(self, text):
        """Hands the visitor's message to the worker. Returns an error message, or None if accepted."""
        with self.lock:
            if self.closed: return "This conversation has ended. Start a new one."
            if self.state == "working": return "Still answering your last message."
            self.state, self.last_used = "working", time.monotonic()
            self.messages += 1
        self.inbox.put(text)
        return None

    def wait(self, seconds):
        """The next thing the worker says, or a 'waiting' note if it is still thinking."""
        try: return self.events.get(timeout=seconds)
        except queue.Empty:
            with self.lock: state = self.state
            return {"type": "waiting" if state == "working" else "idle", **self.status()}

    def close(self):
        with self.lock:
            if self.closed: return
            self.closed = True
        self.inbox.put(None)

    def status(self):
        t = self.talk
        return {"booked": t.booked, "handed_over": t.handed_over is not None, "stuck": t.stuck, "ended": self.closed,
                "messages_left": max(0, LIMITS["max_messages"] - self.messages)}

    # ---- the worker thread
    def _run(self):
        try:
            while True:
                text = self._next_from_visitor()
                self._turn(text)
                if self.talk.handed_over is not None or self.messages >= LIMITS["max_messages"]: break
        except SessionClosed: pass
        finally:
            with self.lock: self.closed = True
            self.on_end(self)

    def _next_from_visitor(self):
        try: text = self.inbox.get(timeout=LIMITS["session_minutes"] * 60)
        except queue.Empty: raise SessionClosed()
        if text is None: raise SessionClosed()
        return text

    def _turn(self, text):
        before, booked_before = len(self.talk.messages), self.talk.booked
        try:
            answer = self.talk.say(text)
            self._emit({"type": "reply", "text": answer}, outcome="reply")
        except Busy:
            # Undo this turn so the visitor can simply send it again. If a booking was really made before the model
            # got stuck in the queue, the code says so itself rather than lose it.
            del self.talk.messages[before:]
            if self.talk.booked and not booked_before:
                self._emit({"type": "reply", "text": f"You're booked. Your reference is {self.talk.booked['ref']}."}, outcome="reply")
            else:
                with self.lock: self.messages -= 1
                self._emit({"type": "busy", "text": "Sorry, the assistant is busy with someone else. Please send that again in a minute."}, outcome="busy")
        except SessionClosed: raise
        except Exception as e:                         # the type only: an exception's message could contain what they typed
            log(f"error in a conversation: {type(e).__name__}")
            with self.lock: self.closed = True
            self._emit({"type": "error", "text": "Sorry, something went wrong on our side. Please start a new conversation."}, outcome="error")

    def _confirm(self, summary):
        self._emit({"type": "confirm", "summary": summary}, outcome="confirm")
        return self._next_from_visitor()

    def _emit(self, event, outcome):
        with self.lock:
            if outcome == "confirm": self.state = "confirm"
            else:
                self.state = "idle"
                if self.talk.handed_over is not None or self.messages >= LIMITS["max_messages"]: self.closed = True
            lines, self.lines[:] = self.lines[:], []
            self.last_used = time.monotonic()
        STATS[outcome] += 1
        self.events.put({**event, "lines": lines, **self.status()})


# ---------------------------------------------------------------- 4. LIMITS AND COUNTS
STATS = defaultdict(int)        # counts only, for the log and /api/health


class Limiter:
    """Counts per visitor address over the last hour, and for the whole site per day. Addresses live in memory only,
    for an hour at most, and are never written anywhere."""

    def __init__(self):
        self.lock, self.hits, self.day, self.today = threading.Lock(), defaultdict(deque), date.today(), 0

    def allow(self, ip, kind, per_hour):
        now = time.monotonic()
        with self.lock:
            q = self.hits[(kind, ip)]
            while q and q[0] < now - 3600: q.popleft()
            if len(q) >= per_hour: return False
            if kind == "message":
                if date.today() != self.day: self.day, self.today = date.today(), 0
                if self.today >= LIMITS["daily_messages"]: return False
                self.today += 1
            q.append(now)
            return True

    def tidy(self):
        now = time.monotonic()
        with self.lock:
            for key in [k for k, q in self.hits.items() if not q or q[-1] < now - 3600]: del self.hits[key]


# ---------------------------------------------------------------- 5. THE APP
class App:
    def __init__(self, model, diary, clinic_port):
        self.model = model
        self.clinic = DemoClinic(diary, clinic_port)
        self.sessions, self.lock, self.limiter = {}, threading.Lock(), Limiter()
        self.clinic.start()
        threading.Thread(target=self._janitor, name="janitor", daemon=True).start()

    def new_session(self, ip):
        with self.lock:
            if len(self.sessions) >= LIMITS["max_sessions"]: return None, "The demo is full right now. Please try again in a few minutes."
            if not self.limiter.allow(ip, "session", LIMITS["ip_sessions_per_hour"]): return None, "You've started a lot of conversations. Please try again later."
            sid = secrets.token_urlsafe(16)
            with self.clinic.lock: s = Session(sid, ip, self.clinic.clinic, self.model, self._ended)
            self.sessions[sid] = s
        STATS["sessions"] += 1
        return s, None

    def get(self, sid):
        with self.lock: return self.sessions.get(sid) if isinstance(sid, str) else None

    def _ended(self, session):
        with self.lock: self.sessions.pop(session.id, None)
        t = session.talk
        if t.booked: STATS["bookings"] += 1
        if t.handed_over is not None: STATS["hand_overs"] += 1

    def clinic_info(self):
        c = self.clinic.clinic
        if c is None: return None
        price = lambda t: "free" if not t["price"] else f"{c.config['currency']}{t['price']}"
        return {"name": c.config["name"], "today": c.today.isoformat(),
                "treatments": [{"name": t["name"], "mins": t["mins"], "price": price(t)} for t in c.treatments.values()],
                "hours": [{"day": day, "open": h and dates.clock(h["open"]), "close": h and dates.clock(h["close"])}
                          for day, h in zip(("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"),
                                            (c.config["hours"].get(str(i % 7)) for i in range(1, 8)))]}

    def _janitor(self):
        """Every 30 seconds: close idle conversations, forget old addresses, and start a fresh diary at midnight."""
        last_log = time.monotonic()
        while True:
            time.sleep(30)
            try:
                idle = time.monotonic() - LIMITS["session_minutes"] * 60
                with self.lock: stale = [s for s in self.sessions.values() if s.last_used < idle and s.state != "working"]
                for s in stale: s.close()
                self.limiter.tidy()
                if self.clinic.date_has_changed():
                    with self.clinic.lock:                  # no new conversation can start while the diary is replaced
                        with self.lock: everyone = list(self.sessions.values())
                        for s in everyone: s.close()        # their conversations used yesterday's diary
                        self.clinic.start()
                if time.monotonic() - last_log > 3600:
                    log("counts so far: " + ", ".join(f"{k} {v}" for k, v in sorted(STATS.items())) + f"; open conversations {len(self.sessions)}")
                    last_log = time.monotonic()
            except BaseException as e:      # Clinic() raises SystemExit if it cannot start: keep trying, don't die
                log(f"janitor: {type(e).__name__}; will try again")

    def health(self):
        model_ok = None
        if self.model.url:
            try:
                with urllib.request.urlopen(self.model.url.rstrip("/") + "/health", timeout=3) as r: model_ok = r.status == 200
            except OSError: model_ok = False
        clinic_ok = self.clinic.clinic is not None and not self.clinic.date_has_changed()
        return {"ok": clinic_ok and model_ok is not False, "model": self.model.label, "model_ok": model_ok, "clinic_ok": clinic_ok,
                "open_conversations": len(self.sessions), "counts": dict(STATS)}


# ---------------------------------------------------------------- 6. THE WEB REQUESTS
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".json": "application/json; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon",
         ".webp": "image/webp", ".txt": "text/plain; charset=utf-8"}
SECURITY = {"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "same-origin",
            "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
            # Only this site's own files may run or load: no outside scripts, fonts or trackers.
            "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"}


class Handler(BaseHTTPRequestHandler):
    app = None
    server_version = "booking-demo"
    sys_version = ""

    def log_message(self, *args):
        pass                    # the default logs every address and path. We log counts instead (see log())

    proxy_header = None         # set by --proxy-header on hosts where every request arrives through their own proxy

    def visitor(self):
        """The visitor's address, for the hourly limits.

        Behind Caddy every request comes from 127.0.0.1, and Caddy puts the real address last in X-Forwarded-For. We
        only believe that header when the request came from Caddy, because anyone else could write whatever they like
        in it. On a hosting platform the request comes from the platform's proxy instead, so --proxy-header names the
        header that platform sets, and we trust it because nothing can reach this program except through that proxy."""
        ip = self.client_address[0]
        if self.proxy_header:
            given = self.headers.get(self.proxy_header)
            return given.split(",")[-1].strip() if given else ip
        forwarded = self.headers.get("X-Forwarded-For")
        if ip in ("127.0.0.1", "::1") and forwarded: ip = forwarded.split(",")[-1].strip()
        return ip

    def send(self, status, body, ctype="application/json; charset=utf-8", cache="no-store"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        for k, v in {**SECURITY, "Content-Type": ctype, "Content-Length": str(len(data)), "Cache-Control": cache}.items(): self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD": self.wfile.write(data)

    def error(self, status, message):
        self.send(status, {"type": "error", "text": message})

    # ---- GET: the page itself, plus two small read-only answers
    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/api/health":                 # 503 when something is wrong, so a monitor can simply check the status
            health = self.app.health(); return self.send(200 if health["ok"] else 503, health)
        if path == "/api/clinic":
            info = self.app.clinic_info()
            return self.send(200, info) if info else self.error(503, "The clinic is restarting. Try again in a moment.")
        if path.startswith("/api/"): return self.error(404, "Not found.")
        if path.endswith("/"): path += "index.html"
        file = os.path.normpath(os.path.join(SITE, path.lstrip("/")))
        if not file.startswith(SITE + os.sep) or not os.path.isfile(file): return self.send(404, b"Not found", "text/plain; charset=utf-8")
        with open(file, "rb") as f: self.send(200, f.read(), TYPES.get(os.path.splitext(file)[1], "application/octet-stream"), "no-cache")

    do_HEAD = do_GET

    # ---- POST: the conversation
    def do_POST(self):
        try: length = int(self.headers.get("Content-Length") or 0)
        except ValueError: length = -1
        if not 0 <= length <= 4096: return self.error(413, "That's too long.")
        try: body = json.loads(self.rfile.read(length) or b"{}"); assert isinstance(body, dict)
        except (ValueError, AssertionError): return self.error(400, "Send JSON.")
        route = {"/api/session": self.start, "/api/chat": self.chat, "/api/poll": self.poll, "/api/end": self.end}.get(self.path)
        if not route: return self.error(404, "Not found.")
        try: route(body)
        except (BrokenPipeError, ConnectionResetError): pass        # they closed the page while waiting

    def start(self, body):
        session, problem = self.app.new_session(self.visitor())
        if problem: return self.error(429, problem)
        self.send(200, {"session": session.id, "fake": isinstance(self.app.model.model, FakeModel),
                        "max_chars": LIMITS["max_chars"], **session.status()})

    def chat(self, body):
        session, text = self.app.get(body.get("session")), body.get("text")
        if not session or session.closed: return self.error(410, "This conversation has ended. Start a new one.")
        if not isinstance(text, str) or not text.strip(): return self.error(400, "Type a message first.")
        text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", text).strip()
        if len(text) > LIMITS["max_chars"]: return self.error(413, f"Please keep messages under {LIMITS['max_chars']} characters.")
        if session.messages >= LIMITS["max_messages"]: return self.error(429, "That's the end of this demo conversation. Start a new one.")
        if not self.app.limiter.allow(self.visitor(), "message", LIMITS["ip_messages_per_hour"]):
            return self.error(429, "You've sent a lot of messages. Please try again later.")
        problem = session.send(text)
        if problem: return self.error(409, problem)
        STATS["messages"] += 1
        self.send(200, session.wait(LIMITS["long_poll"]))

    def poll(self, body):
        """The answer was not ready within one request, so the page asks again. Model replies on a CPU can take a while."""
        session = self.app.get(body.get("session"))
        if not session: return self.error(410, "This conversation has ended. Start a new one.")
        self.send(200, session.wait(LIMITS["long_poll"]))

    def end(self, body):
        session = self.app.get(body.get("session"))
        if session: session.close()
        self.send(200, {"ok": True})


# ---------------------------------------------------------------- 7. START
def start_llama(binary, model, url):
    """Starts llama.cpp's server as a child of this program, for hosts that run a single start command.
    On the Hetzner-style setup in deploy/, systemd runs it as its own service instead."""
    port = url.rsplit(":", 1)[-1].strip("/")
    command = [binary, "-m", model, "--host", "127.0.0.1", "--port", port, "-t", str(os.cpu_count() or 2),
               "-c", os.environ.get("LLAMA_CONTEXT", "12288"), "-np", os.environ.get("LLAMA_SLOTS", "2")]
    process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(600):                                  # loading a few GB from disk can take a minute or two
        if process.poll() is not None: raise SystemExit(f"llama-server stopped while starting (exit code {process.returncode}).")
        try:
            with urllib.request.urlopen(url.rstrip("/") + "/health", timeout=2) as r:
                if r.status == 200: log("llama-server is ready"); return process
        except OSError: pass
        time.sleep(0.5)
    process.terminate(); raise SystemExit("llama-server did not become ready in 5 minutes.")


def main():
    # Every option can also come from an environment variable of the same name in capitals, because some hosts
    # (Render, for one) set the port that way and run a single fixed start command.
    env = lambda name, default=None: os.environ.get(name.upper().replace("-", "_"), default)
    p = argparse.ArgumentParser(description="The booking assistant demo website.")
    p.add_argument("--fake", action="store_true", default=env("fake") == "1", help="a scripted stand-in model, for working on the page")
    p.add_argument("--fake-delay", type=float, default=float(env("fake_delay", 0)), help="seconds the fake model takes, to see the waiting states")
    p.add_argument("--llama", nargs="?", const="http://127.0.0.1:8080", default=env("llama_url"), help="the llama.cpp server's address (LLAMA_URL)")
    p.add_argument("--llama-server", default=env("llama_server"), help="start this llama-server program ourselves, with --model")
    p.add_argument("--model", default=env("model_path"), help="the GGUF file for --llama-server (MODEL_PATH)")
    p.add_argument("--host", default=env("host", "127.0.0.1"), help="127.0.0.1 behind Caddy; 0.0.0.0 on a host whose proxy connects from outside")
    p.add_argument("--port", type=int, default=int(env("port", 8000)))
    p.add_argument("--diary", default=env("diary", os.path.join(HERE, "demo-diary")), help="the demo diary folder. It is wiped at start-up")
    p.add_argument("--clinic-port", type=int, default=int(env("clinic_port", settings.PRACTICE_PORT + 4)))
    p.add_argument("--proxy-header", default=env("proxy_header"), help="trust this header for the visitor's address (only behind a platform proxy)")
    for k, v in LIMITS.items(): p.add_argument("--" + k.replace("_", "-"), type=type(v), default=type(v)(env(k, v)))
    if "--claude" in sys.argv: raise SystemExit("Not on a public page: every visitor's message would be paid for. Use check.py --claude.")
    a = p.parse_args()
    LIMITS.update({k: getattr(a, k) for k in LIMITS})
    Handler.proxy_header = a.proxy_header
    llama_process = None
    if a.llama_server:
        if not a.model: raise SystemExit("--llama-server needs --model, the GGUF file to load.")
        a.llama = a.llama or "http://127.0.0.1:8080"
        llama_process = start_llama(a.llama_server, a.model, a.llama)
    model = FakeModel(a.fake_delay) if a.fake else pick_model(["--llama", a.llama] if a.llama else [])
    Handler.app = App(OneAtATime(model, LIMITS["model_wait"]), a.diary, a.clinic_port)
    # Python's default queue for connections waiting to be accepted holds only 5. A burst of visitors (or Caddy
    # opening several connections at once) would find the door shut, so allow more.
    ThreadingHTTPServer.request_queue_size = 128
    server = ThreadingHTTPServer((a.host, a.port), Handler)
    server.daemon_threads = True
    # systemd stops the service with SIGTERM. Treat it like Ctrl+C, so the clinic server is stopped with us
    # rather than left running on its port.
    def stop(*_): raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop)
    log(f"demo running at http://{a.host}:{a.port} with {Handler.app.model.label}")
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally:
        server.server_close(); Handler.app.clinic.close()
        if llama_process: llama_process.terminate(); llama_process.wait()


if __name__ == "__main__":
    main()
