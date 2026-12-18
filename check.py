"""Runs every test case and counts what really happened.   python check.py            the model in settings.py
                                                          python check.py --show     print each conversation too
                                                          python check.py --claude   the same test on Claude, to compare
                                                          python check.py --llama    the GGUF copy, as the live server runs it

Run this before AND after every change. If you change two things at once, you won't know which one mattered."""
import os, shutil, sys, time
import dates, settings
from assistant import Conversation, pick_model
from clinic import Clinic
from test_cases import CASES

PORT, DIARY = settings.PRACTICE_PORT + 1, "test-diary"        # a fresh, empty diary for every case

def run(model, case, show):
    shutil.rmtree(os.path.join(os.path.dirname(os.path.abspath(__file__)), DIARY), ignore_errors=True)
    lines = list(case["says"])
    with Clinic(DIARY, PORT) as clinic:
        def confirm(summary):
            answer = lines.pop(0) if lines else "no"; show(f"SUMMARY {summary!r}\n   client: {answer}"); return answer
        talk = Conversation(model, clinic, confirm, show)
        while lines and talk.handed_over is None:
            text = lines.pop(0); show(f"client: {text}"); show(f"ASSISTANT: {talk.say(text)}")
        problems, want = [], case["expect"]
        if "booked" in want:
            got = talk.booked and (talk.booked["treatment"], talk.booked["date"], talk.booked["time"])
            target = want["booked"] and (want["booked"][0], dates.read_day(want["booked"][1], clinic.today)[0].isoformat(), want["booked"][2])
            if got != target: problems.append(f"diary has {got or 'nothing'}, should have {target or 'nothing'}")
        if want.get("handed_over") and talk.handed_over is None: problems.append("did not hand over to a person")
        if talk.stuck: problems.append("went round in circles until the code stopped it")
        if talk.false_claim: problems.append("told the client it was booked when it was not")
    return problems

if __name__ == "__main__":
    show = (lambda line: print("   " + line.replace("\n", "\n   "))) if "--show" in sys.argv else (lambda line: None)
    model = pick_model(sys.argv); passed = 0; began = time.time()
    print(getattr(model, "label", f"Model {settings.MODEL}, adapter {settings.ADAPTER or 'none'}"))
    for case in CASES:
        problems = run(model, case, show); passed += not problems
        print(f"  {'pass' if not problems else 'FAIL'}  {case['name']}" + (f": {'; '.join(problems)}" if problems else ""))
    n, p = len(CASES), passed / len(CASES)                    # the Wilson interval from Day 6: how far to trust the score
    mid, half = (p + 1.92 / n) / (1 + 3.84 / n), 1.96 * ((p * (1 - p) / n + 0.96 / n ** 2) ** 0.5) / (1 + 3.84 / n)
    print(f"{passed} of {n} passed in {time.time() - began:.0f} seconds. The true rate is probably between {max(0, mid - half):.0%} and {min(1, mid + half):.0%}.")
    if n < 30: print("That range is wide because there are few cases. Add more before you trust a comparison.")
    shutil.rmtree(DIARY, ignore_errors=True)
