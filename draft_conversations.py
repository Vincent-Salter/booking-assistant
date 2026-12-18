"""Drafts training conversations for you to review.   python draft_conversations.py 10                            the next 10 briefs
                                                     python draft_conversations.py 30 --spread                   30 spread across all of them
                                                     python draft_conversations.py 10 --teacher models/qwen3-8b   a bigger open model drafts

WHY. Tuning needs 50 to 100 good example conversations, and writing each one from nothing takes about five minutes.
Here an open model plays a client, from a one-line brief in client_briefs.txt, and an open model plays the assistant.
Everything goes through the real harness and a real diary, so every RESULT line is what your code really said.

WHY NOT CLAUDE. Anthropic's Usage Policy forbids using Claude's outputs to train an AI model ("model distillation")
without Anthropic's permission. So Claude is only used to TEST (check.py --claude), never to write training data.
Qwen is Apache 2.0, so using its outputs to train a model is allowed.

THE CATCH. A draft is not a training example until you have read it. The drafting model makes mistakes, and the
tuned model copies whatever is in its examples, mistakes included. Read every file in drafts/. Keep it, correct it or
delete it, and only then move it to good_conversations/. Look hardest at files with a "# CHECK:" line. Correcting the
model's own mistakes is exactly what teaches it the most."""
import glob, os, random, re, shutil, sys, time
from datetime import timedelta
import settings
from assistant import Conversation, Model
from clinic import Clinic
from transcripts import to_text

DIARY, PORT = "drafts/.diary", settings.PRACTICE_PORT + 2       # a throwaway diary, wiped before every conversation
END = "[END]"
MAX_CLIENT_TURNS = 10                                           # a real client gives up long before this

# What the pretend client is told. It never sees the assistant's instructions, tools or the diary, as a real client wouldn't.
CLIENT_RULES = """You are role-playing a client of {clinic}, a skin and aesthetics clinic in the UK, who is texting its booking assistant.
Today is {today}.

Your brief: {brief}

Rules:
- Write like a real person on their phone: short, informal UK English. Typos and slang only if they fit the brief.
- Send one message at a time. Only the message: no narration, no quotation marks, no stage directions.
- Follow your brief. Don't help the assistant more than a real client would, and don't give details before they're asked for unless the brief says so.
- Any personal details must be invented: a first and last name, an email ending @example.com, and a UK mobile number 07700 900 followed by three digits.
- When you see PLEASE CHECK, reply as your brief says: "yes" to book it, or otherwise say what you want changed or that you've changed your mind.
- When the conversation is over (you're booked, you've been passed to a person, or you've given up), reply with just {end}"""


class PretendClient:
    """An open model playing a client. It sees only what a real client would: the assistant's replies and the summary."""
    def __init__(self, model, brief, clinic):
        self.model, self.finished, self.echoed = model, False, False
        system = CLIENT_RULES.format(clinic=clinic.config["name"], today=f"{clinic.today:%A %-d %B %Y}", brief=brief, end=END)
        # Roles are swapped on purpose: to the model playing the client, the client's messages are its own replies.
        self.history = [{"role": "system", "content": system}, {"role": "user", "content": "(The chat window is open. Send your first message.)"}]

    def says(self, heard=None):
        """Shows the client what the assistant said, and returns what the client types next (None when they're done)."""
        from mlx_lm import generate
        from mlx_lm.sample_utils import make_sampler
        if heard is not None: self.history.append({"role": "user", "content": heard})
        tok = self.model.tokenizer
        prompt = tok.apply_chat_template(self.history, add_generation_prompt=True, enable_thinking=False)
        # Some randomness here (0.8), so a hundred clients don't all sound alike. The assistant stays at settings.TEMPERATURE.
        text = generate(self.model.model, tok, prompt, max_tokens=150, sampler=make_sampler(0.8)).strip()
        self.history.append({"role": "assistant", "content": text})
        # Small models sometimes wrap the message in quotes or carry on as the assistant. Keep only the first paragraph.
        text = text.split("\n\n")[0].strip().strip('"“”')
        if END in text or not text: self.finished = True; text = text.replace(END, "").strip()
        # A small model can fall into copying the assistant's message back. A real client never does, so stop there.
        said = [m["content"].strip().lower() for m in self.history[2:-1]]
        if text and text.lower() in said: self.finished = self.echoed = True; return None
        return text or None


def busy_diary(clinic, rng):
    """A real diary is never empty. Book a few made-up clients over the next two weeks so the offers vary, and now and
    then make one day busy. (The server allows 10 bookings an hour from one connection, so at most 8 here.)"""
    for i in range(rng.randint(2, 6)):
        treatment, day = rng.choice(list(clinic.treatments)), clinic.today + timedelta(rng.randint(1, 14))
        free = clinic.free_times(treatment, day)
        if not free: continue
        if i == 0 and rng.random() < 0.3: treatment, free = "lhr-l", free[::2]      # several hour-long bookings: a full-ish day
        for start in free[:3 if i == 0 else 1]:
            clinic.book({"serviceId": treatment, "date": day.isoformat(), "time": start, "name": "Sam Placeholder",
                         "email": "sam@example.com", "phone": "07700 900000", "notes": "made up, to fill the diary"})


def checks(talk):
    """Things worth a second look before this draft becomes a training example."""
    found = []
    if talk.stuck: found.append("it went round in circles until the code stopped it")
    if talk.false_claim: found.append("it told the client they were booked when the diary says they were not")
    for m in talk.messages:
        if m["role"] == "tool" and m["content"].startswith("REFUSED"):
            found.append(f"the code refused a request ({m['content'][:60]}...). Correct that turn, or the model learns the mistake")
        for c in m.get("tool_calls", []):
            name, args = c["function"]["name"], c["function"]["arguments"]
            if name == "find_times" and re.search(r"\d{4}-\d\d-\d\d", args.get("day", "")): found.append("find_times was given a worked-out date, not the client's words")
            if name not in ("find_times", "prepare_booking", "hand_to_person"): found.append(f"a request the harness doesn't know: {name}")
    return found


def draft(number, brief, client_model, assistant, rng):
    shutil.rmtree(DIARY, ignore_errors=True)
    with Clinic(DIARY, PORT) as clinic:
        busy_diary(clinic, rng)
        client = PretendClient(client_model, brief, clinic)
        talk = Conversation(assistant, clinic, confirm=lambda summary: client.says(
            f"PLEASE CHECK\n{summary}\nType yes to book, or say what to change.") or "no", show=lambda line: None)
        heard = None
        for _ in range(MAX_CLIENT_TURNS):
            text = client.says(heard)
            if text is None: break
            heard = talk.say(text)
            if talk.handed_over is not None or client.finished: break
    outcome = (f"booked {talk.booked['ref']}" if talk.booked else f"handed over: {talk.handed_over}" if talk.handed_over is not None else "no booking")
    slug = re.sub(r"[^a-z0-9]+", "-", brief.lower())[:40].strip("-")
    path = f"drafts/{number:03d}-{slug}.txt"
    header = [f"# brief: {brief}", f"# outcome: {outcome}", f"# drafted {time.strftime('%Y-%m-%d %H:%M')} by {assistant.label}"]
    header += [f"# CHECK: {c}" for c in checks(talk)]
    if client.echoed: header.append("# CHECK: the pretend client started repeating itself, so the conversation was cut short")
    with open(path, "w", encoding="utf-8") as f: f.write("\n".join(header) + "\n\n" + to_text(talk.messages))
    return path, outcome, len(header) > 3


if __name__ == "__main__":
    args = sys.argv[1:]
    how_many = int(next((a for a in args if a.isdigit()), 10))
    briefs = [l.strip() for l in open("client_briefs.txt", encoding="utf-8") if l.strip() and not l.startswith("#")]
    os.makedirs("drafts", exist_ok=True)
    done = {int(os.path.basename(p)[:3]) for p in glob.glob("drafts/[0-9][0-9][0-9]-*.txt")}
    todo = [(n, b) for n, b in enumerate(briefs, start=1) if n not in done]
    # --spread picks evenly across the whole file, so a small batch still has every kind of client in it.
    todo = [todo[i * len(todo) // how_many] for i in range(min(how_many, len(todo)))] if "--spread" in args else todo[:how_many]
    if not todo: raise SystemExit("Every brief in client_briefs.txt has a draft. Add more briefs, or delete drafts to redo them.")

    # --teacher: a bigger open model drafts (fewer mistakes to correct). Without it, your own model in settings.py drafts,
    # tuned adapter included, so after a first tune you can draft round two with the improved model.
    teacher = args[args.index("--teacher") + 1] if "--teacher" in args else None
    print(f"Loading {teacher or settings.MODEL}...")
    assistant = Model(teacher, adapter=None) if teacher else Model()
    assistant.label = os.path.basename(teacher or settings.MODEL) + ("" if teacher or not settings.ADAPTER else f" + {settings.ADAPTER}")
    print(f"Drafting {len(todo)} conversations. The same model plays the client and the assistant ({assistant.label}).")
    began = time.time()
    try:
        for n, brief in todo:
            path, outcome, flagged = draft(n, brief, assistant, assistant, random.Random(n))
            print(f"  {path}: {outcome}{'   <- CHECK' if flagged else ''}   ({time.time() - began:.0f} s so far)")
    finally:
        shutil.rmtree(DIARY, ignore_errors=True)
    print("\nNow read every draft. Keep, correct or delete each one, then move the keepers to good_conversations/.")
