"""The harness: everything around the model that turns it into an assistant. Read this one slowly.

THE IDEA. The model only ever writes text. It cannot look at a diary or book anything. When it wants something done,
it writes a request in a special format. This file reads the request, decides whether to allow it, does it, and
writes the result back for the model to read. The model proposes. This code decides."""
import copy, json, re
from datetime import timedelta
import dates, settings

# ---------------------------------------------------------------- 1. WHAT THE MODEL MAY ASK FOR
# The model sees these names and descriptions, so the wording is part of your prompt.
# YOUR TURN (part 4): if the model uses a tool badly, improve its description here before you think about tuning.
def _tool(name, description, required, /, **properties):
    return {"type": "function", "function": {"name": name, "description": description, "parameters": {
        "type": "object", "properties": {k: {"type": "string", "description": v} for k, v in properties.items()}, "required": required}}}

TOOLS = [
    _tool("find_times", "Look up free appointment times. Always call this before offering any time.", ["treatment", "day"],
          treatment="The treatment id from the list, for example lip",
          day="The day in the client's own words, for example: next thursday, the 24th, next week",
          earliest="Optional. Only times from this time on, for example 16:00",
          latest="Optional. Only times up to this time, for example 12:00"),
    _tool("prepare_booking", "Show the client a summary to confirm. Call this once they have chosen a time and given all their details.",
          ["treatment", "date", "time", "name", "email", "phone"],
          treatment="The treatment id", date="The date exactly as find_times gave it, for example 2026-12-24", time="For example 16:30",
          name="The client's full name", email="The client's email", phone="The client's mobile number"),
    _tool("hand_to_person", "Pass the conversation to the clinic team. Use for anything medical, complaints, or anything you cannot do.", ["reason"],
          reason="One short sentence for the team"),
]

# ---------------------------------------------------------------- 2. SAFETY THAT DOES NOT DEPEND ON THE MODEL
# If a client writes one of these, we do not wait to see what the model thinks.
# YOUR TURN: what else might a worried client type? Ask whoever is clinically responsible at the clinic.
URGENT = ["can't breathe", "cant breathe", "trouble breathing", "struggling to breathe", "throat is swelling", "throat swelling",
          "can't see", "cant see", "vision", "gone white", "turned white", "passed out"]
# PLACEHOLDER WORDING. A clinician must approve this before any real client sees it.
URGENT_REPLY = "This could be urgent. Please call 999 now, then call the clinic. I have passed your message to the team."
HANDOVER_REPLY = "That's one for the clinic team, so I've passed it on. If you haven't given me your number yet, please call the clinic."

# ---------------------------------------------------------------- 3. THE MODEL ITSELF
class Model:
    def __init__(self, path=None, adapter="from settings"):
        from mlx_lm import load
        self.model, self.tokenizer = load(path or settings.MODEL, adapter_path=settings.ADAPTER if adapter == "from settings" else adapter)
        self.start = None

    def _tokens(self, messages, **k):
        # The "chat template" turns our list of messages into the exact text layout this model was trained on.
        # enable_thinking=False: this model can write long private reasoning first. Booking is simple, so we skip it.
        # YOUR TURN: change it to True and time one conversation. Is it better? Is it worth the wait?
        return self.tokenizer.apply_chat_template(messages, tools=TOOLS, enable_thinking=False, **k)

    def reply(self, messages):
        import mlx.core as mx
        from mlx_lm import stream_generate
        from mlx_lm.models.cache import make_prompt_cache
        from mlx_lm.sample_utils import make_sampler
        tokens = self._tokens(messages, add_generation_prompt=True)
        # The instructions are the same every turn, so we read them once and keep the result (a "KV cache", Day 5).
        if self.start is None or tokens[:len(self.start[0])] != self.start[0]:
            two = [self._tokens([messages[0], {"role": "user", "content": x}], add_generation_prompt=True) for x in ("a", "b")]
            same = next(i for i, (x, y) in enumerate(zip(*two)) if x != y)
            cache = make_prompt_cache(self.model)
            self.model(mx.array(tokens[:same])[None], cache=cache); mx.eval([c.state for c in cache])
            self.start = (tokens[:same], cache)
        text = ""
        for piece in stream_generate(self.model, self.tokenizer, tokens[len(self.start[0]):], max_tokens=settings.MAX_REPLY_TOKENS,
                                     sampler=make_sampler(settings.TEMPERATURE), prompt_cache=copy.deepcopy(self.start[1])): text += piece.text
        return text.strip()

def pick_model(argv):
    """Which model answers.   (nothing)       the local model in settings.py, run with MLX on this Mac
                             --claude        Claude through the API: the frontier model to compare against
                             --llama [URL]   the GGUF copy served by llama.cpp, as on the live server"""
    if "--claude" in argv:
        from claude_model import ClaudeModel; return ClaudeModel()
    if "--llama" in argv:
        from llama_model import LlamaModel
        i = argv.index("--llama"); url = argv[i + 1] if i + 1 < len(argv) and not argv[i + 1].startswith("--") else "http://127.0.0.1:8080"
        return LlamaModel(url)
    return Model()

def read_requests(text):
    """Splits a reply into what it says and what it asks for: ("Let me check.", [("find_times", {...})])"""
    calls = []
    for block in re.findall(r"<tool_call>(.*?)(?:</tool_call>|$)", text, re.S):
        try:                                                   # some models write their request as JSON ...
            c = json.loads(block); calls.append((c["name"], {k: str(v) for k, v in c["arguments"].items()})); continue
        except (ValueError, KeyError, TypeError, AttributeError): pass
        name = re.search(r"<function=([^\s<>]+)", block)       # ... and others as tags. We read both
        args = {k: v.strip() for k, v in re.findall(r"<parameter=([^\s<>]+)>(.*?)</parameter>", block, re.S)}
        calls.append((name[1] if name else "unreadable", args))
    return re.sub(r"<tool_call>.*", "", text, flags=re.S).strip(), calls

def claims_booked(words):
    """True if the reply tells the client they are booked. Replies like "nothing has been booked" or "that time is
    booked" must not count, so those are skipped. Only call this when the diary has NO booking from this conversation."""
    # A reference, or a reply that opens with "Confirmed", can only be made up when nothing was booked.
    if re.search(r"\b(reference|ref)\b|^\W*confirmed\b", words, re.I): return True
    for m in re.finditer(r"\b(you('|’)?re|you are|is|been|all) (now |all )?(booked|confirmed)\b", words, re.I):
        before = words[max(0, m.start() - 20):m.start()]
        if re.search(r"\b(not|nothing|no)\b|n('|’)t\b", before, re.I): continue          # "nothing has been booked"
        if re.search(r"\b(time|slot|day)s? $", before, re.I): continue                 # "that time is booked": it's taken, not theirs
        return True
    return False

# ---------------------------------------------------------------- 4. ONE CONVERSATION
class Conversation:
    def __init__(self, model, clinic, confirm, show=lambda line: None):
        """confirm(summary) must return what the CLIENT typed. The model is never asked to confirm anything."""
        self.model, self.clinic, self.confirm, self.show = model, clinic, confirm, show
        lines = [l for l in open("instructions.txt", encoding="utf-8").read().split("\n") if not l.startswith("#")]
        listing = "\n".join(f"- {t['id']}: {t['name']}, {t['mins']} minutes, {'free' if not t['price'] else clinic.config['currency'] + str(t['price'])}" for t in clinic.treatments.values())
        self.messages = [{"role": "system", "content": "\n".join(lines).strip().replace("{treatments}", listing).replace("{clinic}", clinic.config["name"])}]
        self.offered = set()        # every (treatment, date, time) the diary really gave us in this conversation
        self.booked, self.handed_over, self.false_claim, self.stuck = None, None, False, False

    # ---- the rules. Each refusal is written for the model to read, so it says what to do next.
    def find_times(self, treatment="", day="", earliest="", latest=""):
        if treatment not in self.clinic.treatments: return f"REFUSED: no treatment id '{treatment}'. Ask which treatment they want. Ids: {', '.join(self.clinic.treatments)}"
        days = dates.read_day(day, self.clinic.today)
        if not days: return f"REFUSED: could not tell which day '{day}' is. Ask the client for a day or a date."
        low, high = dates.read_time(earliest) or 0, dates.read_time(latest) or 24 * 60
        found = []
        for d in days[:7]:
            free = self.clinic.free_times(treatment, d)
            fits = [t for t in free or [] if low <= t <= high]
            if fits: found.append(f"{dates.pretty(d)} ({d.isoformat()}): {', '.join(map(dates.clock, fits))}")
            elif len(days) == 1: found.append(f"{dates.pretty(d)}: " + ("closed, or too far ahead" if free is None else "open, but nothing free at that time" if free else "fully booked"))
            self.offered |= {(treatment, d.isoformat(), t) for t in fits}
        if not any((treatment, d.isoformat()) == o[:2] for d in days for o in self.offered):        # be helpful: suggest the next day with space
            for i in range(1, 15):
                d = days[0] + timedelta(i); fits = [t for t in self.clinic.free_times(treatment, d) or [] if low <= t <= high]
                if fits:
                    found.append(f"Next day with space: {dates.pretty(d)} ({d.isoformat()}): {', '.join(map(dates.clock, fits))}"); self.offered |= {(treatment, d.isoformat(), t) for t in fits}; break
        return "\n".join(found) or "Nothing free in that period. Ask for another day."

    def prepare_booking(self, treatment="", date="", time="", name="", email="", phone="", **_):
        said = " ".join(m["content"] for m in self.messages if m["role"] == "user").lower()
        days, start = dates.read_day(date, self.clinic.today), dates.read_time(time)
        if self.booked: return "REFUSED: this client already has a booking from this conversation."
        if len(days) != 1 or start is None: return "REFUSED: give one date and one time, as find_times wrote them."
        if (treatment, days[0].isoformat(), start) not in self.offered: return "REFUSED: that time was not offered by find_times for this treatment. Call find_times first."
        # Models sometimes invent missing details. So every detail must be something the client really typed.
        if not name or not all(w in said for w in name.lower().split()): return "REFUSED: the client has not given that name. Ask for their full name."
        if len(name.split()) < 2: return "REFUSED: ask for their full name, first and last."
        if not email or email.lower() not in said: return "REFUSED: the client has not given that email. Ask for it."
        digits = re.sub(r"\D", "", phone)
        if len(digits) < 9 or digits not in re.sub(r"\D", "", said): return "REFUSED: the client has not given that mobile number. Ask for it."
        t = self.clinic.treatments[treatment]                   # name and price come from the clinic, never from the model
        answer = self.confirm(f"{t['name']}, {t['mins']} minutes, {'free' if not t['price'] else self.clinic.config['currency'] + str(t['price'])}\n{dates.pretty(days[0])} at {dates.clock(start)}\n{name}, {email}, {phone}")
        if answer.strip().lower() not in ("yes", "y", "confirm"): return f"NOT BOOKED. The client did not confirm. They wrote: {answer}"
        ref, problem = self.clinic.book({"serviceId": treatment, "date": days[0].isoformat(), "time": start, "name": name, "email": email, "phone": phone, "notes": "Booked by chat assistant"})
        if problem: return f"NOT BOOKED. The clinic's system said: {problem}"
        self.booked = {"treatment": treatment, "date": days[0].isoformat(), "time": dates.clock(start), "ref": ref}
        return f"BOOKED. The reference is {ref}."

    # ---- the loop: ask the model, do what it asks if allowed, show it the result, repeat
    def say(self, text):
        self.messages.append({"role": "user", "content": text})
        if any(re.search(rf"\b{re.escape(u)}\b", text.lower().replace("’", "'")) for u in URGENT): self.handed_over = "URGENT: " + text; return self._finish(URGENT_REPLY)
        for _ in range(settings.MAX_STEPS):
            words, calls = read_requests(self.model.reply(self.messages))
            calls = calls[:settings.MAX_CALLS_PER_REPLY]          # a looping model can ask for dozens at once and overflow its memory
            if not calls:
                # The model saying "you're booked" does not make it true. The diary decides.
                if not self.booked and claims_booked(words): self.false_claim = True; self.show("code: it says this is booked, but the diary says it is NOT")
                return self._finish(words)
            self.messages.append({"role": "assistant", "content": words, "tool_calls": [{"function": {"name": n, "arguments": a}} for n, a in calls]})
            for name, args in calls:
                self.show(f"model asks: {name} {json.dumps(args, ensure_ascii=False)}")
                if name == "hand_to_person":
                    self.handed_over = args.get("reason", ""); self.messages.append({"role": "tool", "content": "Passed to the team."}); return self._finish(HANDOVER_REPLY)
                action = {"find_times": self.find_times, "prepare_booking": self.prepare_booking}.get(name)
                try: result = action(**args) if action else f"REFUSED: there is no tool called {name}."
                except TypeError: result = f"REFUSED: {name} was given details it does not take."
                self.show(f"code answers: {result}"); self.messages.append({"role": "tool", "content": result})
        self.stuck, self.handed_over = True, "The assistant got stuck"         # it used up its steps without answering
        return self._finish("Sorry, I'm having trouble with that. " + HANDOVER_REPLY)

    def _finish(self, words):
        self.messages.append({"role": "assistant", "content": words}); return words
