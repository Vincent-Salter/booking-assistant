"""Starts your clinic server with a separate practice diary, and talks to it. Your real diary is never opened.

Nothing in here needs changing. The point to notice: the server has the final say. Even if the model AND our own
checks got something wrong, server.js still refuses a closed day, a past time or a double booking."""
import json, os, shutil, subprocess, time, urllib.error, urllib.request
from datetime import date
import settings

HERE = os.path.dirname(os.path.abspath(__file__))


class Clinic:
    def __init__(self, diary="practice-diary", port=settings.PRACTICE_PORT):
        self.url = f"http://127.0.0.1:{port}"
        folder = os.path.normpath(os.path.join(HERE, settings.CLINIC_FOLDER))
        diary = os.path.join(HERE, diary); os.makedirs(diary, exist_ok=True)
        # The real diary is <clinic folder>/data. Refuse to go anywhere near it.
        if os.path.realpath(diary).startswith(os.path.realpath(folder)): raise SystemExit("The practice diary must not be inside the clinic folder.")
        if not shutil.which("node"): raise SystemExit("Node is needed to run the clinic server.")
        env = {**os.environ, "DATA_DIR": diary, "PORT": str(port), "HOST": "127.0.0.1"}
        self.log = open(os.path.join(diary, "server.log"), "w")
        try:                                                   # something already on that port would answer for us, with its own diary
            urllib.request.urlopen(f"{self.url}/api/config", timeout=1); raise SystemExit(f"Port {port} is already in use, perhaps by chat.py or check.py in another window. Close that first.")
        except OSError: pass
        self.process = subprocess.Popen(["node", "server.js"], cwd=folder, env=env, stdout=self.log, stderr=self.log)
        for _ in range(50):
            if self.process.poll() is not None: raise SystemExit(f"The clinic server could not start (is something else using port {port}?). See {self.log.name}")
            try: self.config = self._get("/api/config"); break
            except OSError: time.sleep(0.1)
        else: self.close(); raise SystemExit("The clinic server did not answer.")
        self.treatments = {s["id"]: s for s in self.config["services"]}
        self.today = date.fromisoformat(self.config["today"])

    def _get(self, path):
        with urllib.request.urlopen(self.url + path, timeout=10) as r: return json.load(r)

    def free_times(self, treatment, day):
        """Free start times on a day, in minutes after midnight. Returns None if the clinic is closed that day."""
        days = self._get(f"/api/availability?service={treatment}&month={day:%Y-%m}")["days"]
        slots = days.get(day.isoformat())
        return None if slots is None else [s["start"] for s in slots if s["free"]]

    def book(self, details):
        """Really makes the booking. Returns (reference, None) or (None, the reason it was refused)."""
        request = urllib.request.Request(self.url + "/api/bookings", json.dumps(details).encode(), {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=10) as r: return json.load(r)["ref"], None
        except urllib.error.HTTPError as e: return None, json.load(e)["error"]

    def close(self):
        self.process.terminate(); self.process.wait(); self.log.close()

    def __enter__(self): return self
    def __exit__(self, *_): self.close()
