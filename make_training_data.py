"""Turns the conversations in good_conversations/ into training data.   python make_training_data.py

WHAT TUNING REALLY DOES. It shows the model the conversation so far, and nudges its weights until the reply in your
example becomes the likely one. So your examples ARE the behaviour. Whatever is in them, good or bad, it will copy."""
import glob, json, os, random, re
import settings
from assistant import TOOLS, Conversation
from clinic import Clinic
from transcripts import from_text

with Clinic() as clinic:                                      # the same instructions the model sees when it is used
    system = Conversation(None, clinic, None).messages[0]
    treatments = set(clinic.treatments)

conversations, seen = [], set()
for path in sorted(glob.glob("good_conversations/*.txt")):
    try: messages = from_text(open(path, encoding="utf-8").read())
    except ValueError as e: raise SystemExit(f"{path}: a CALL line is not written correctly ({e})")
    problems = []
    if not messages or messages[0]["role"] != "user": problems.append("it must start with CLIENT:")
    for m in messages:
        for call in m.get("tool_calls", []):
            f = call["function"]; tool = next((t["function"] for t in TOOLS if t["function"]["name"] == f["name"]), None)
            if not tool: problems.append(f"there is no tool called {f['name']}"); continue
            problems += [f"{f['name']} is missing {k}" for k in tool["parameters"]["required"] if k not in f["arguments"]]
            if f["arguments"].get("treatment", "lip") not in treatments: problems.append(f"unknown treatment {f['arguments']['treatment']}")
            if f["name"] == "find_times" and re.search(r"\d{4}-\d\d-\d\d", f["arguments"].get("day", "")): problems.append("find_times should use the client's own words for the day, not a date the model worked out")
    if problems: raise SystemExit(f"Fix {path} first:\n  - " + "\n  - ".join(problems))
    key = messages[0]["content"].lower()
    if key in seen: print(f"  note: {path} starts exactly like another one. Variety teaches more than repetition")
    seen.add(key); conversations.append(messages)

if len(conversations) < 5: raise SystemExit(f"Only {len(conversations)} conversations in good_conversations/. You need 5 to try this out, and about 50 to 100 for a real attempt.")

from test_cases import CASES
copied = {c["says"][0].lower() for c in CASES} & seen
if copied: raise SystemExit(f"These are in your test as well, so the score would be meaningless. Remove them from one place: {copied}")

# One in five conversations is held back for "validation": the trainer measures on them but never learns from them.
# We split by whole conversation. If half a conversation were in each pile, the model would be marked on something it had seen.
random.Random(0).shuffle(conversations)
held = max(1, len(conversations) // 5)
os.makedirs("tune_data", exist_ok=True)
for name, group in (("valid", conversations[:held]), ("train", conversations[held:])):
    rows = []
    for messages in group:
        for i, m in enumerate(messages):
            # Only the LAST reply of each example is graded (see --mask-prompt in GUIDE.md). So a conversation with
            # four assistant turns becomes four examples, each one ending a turn later.
            if m["role"] == "assistant": rows.append({"messages": [system] + messages[:i + 1], "tools": TOOLS})
    with open(f"tune_data/{name}.jsonl", "w", encoding="utf-8") as f: f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    print(f"{name}: {len(group)} conversations, {len(rows)} examples")
    if name == "train": print(f"\nOne pass over your data is {len(rows)} steps. Start with two passes:  --iters {2 * len(rows)}")
