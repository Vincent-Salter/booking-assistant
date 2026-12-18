"""Proves that llama_model.py lays out a conversation exactly as MLX and the trainer do.

    .venv/bin/python serving/check_template.py                    uses the tokenizer in models/qwen3-4b
    .venv/bin/python serving/check_template.py models/qwen3-1.7b  or any other downloaded model folder

The model only behaves as tuned if the text it reads on the server is the text it was trained on, character for
character. This builds conversations shaped like the real ones (tools, several tool calls, £ signs, accented names)
and compares our text with the tokenizer's own apply_chat_template. Any difference is printed and fails the check."""
import os, sys
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from llama_model import TEMPLATE, load_template, render

SYSTEM = {"role": "system", "content": "You are the booking assistant for Hollin Skin Clinic.\n\nTreatments (id, name, length, price):\n- lip: Lip filler, 45 minutes, £250"}
CALL = lambda tool, /, **args: {"function": {"name": tool, "arguments": args}}

CONVERSATIONS = {
    "first message": [SYSTEM, {"role": "user", "content": "Hi, can I book lip filler next Thursday around 4pm?"}],
    "after a tool result": [SYSTEM,
        {"role": "user", "content": "Hi, can I book lip filler next Thursday around 4pm?"},
        {"role": "assistant", "content": "", "tool_calls": [CALL("find_times", treatment="lip", day="next thursday", earliest="16:00")]},
        {"role": "tool", "content": "Thursday 24 December 2026 (2026-12-24): 16:00, 16:30"}],
    "words and a call together, then an answer": [SYSTEM,
        {"role": "user", "content": "lips a week on friday after 5 pls"},
        {"role": "assistant", "content": "Let me look.", "tool_calls": [CALL("find_times", treatment="lip", day="a week on friday", earliest="17:00")]},
        {"role": "tool", "content": "Friday 1 January 2027: closed, or too far ahead"},
        {"role": "assistant", "content": "We're closed that day. Would Saturday 2 January suit you?"},
        {"role": "user", "content": "yes, Zoë Ní Bhriain, zoe@example.com, 07700 900456"}],
    "two calls at once, two results": [SYSTEM,
        {"role": "user", "content": "Can I do a facial or a peel next Wednesday?"},
        {"role": "assistant", "content": "", "tool_calls": [CALL("find_times", treatment="facial", day="next wednesday"), CALL("find_times", treatment="peel", day="next wednesday")]},
        {"role": "tool", "content": "Wednesday 23 December 2026 (2026-12-23): 10:00, 11:00"},
        {"role": "tool", "content": "Wednesday 23 December 2026 (2026-12-23): 10:00, 10:30 & later"}],
    "a refusal from our code, then a booking": [SYSTEM,
        {"role": "user", "content": "Book me in for lip filler 2026-12-24 at 16:00. Maya Osei, maya.osei@example.com, 07700 900123"},
        {"role": "assistant", "content": "", "tool_calls": [CALL("prepare_booking", treatment="lip", date="2026-12-24", time="16:00", name="Maya Osei", email="maya.osei@example.com", phone="07700 900123")]},
        {"role": "tool", "content": "REFUSED: that time was not offered by find_times for this treatment. Call find_times first."},
        {"role": "assistant", "content": "", "tool_calls": [CALL("find_times", treatment="lip", day="2026-12-24")]},
        {"role": "tool", "content": "Thursday 24 December 2026 (2026-12-24): 16:00"},
        {"role": "assistant", "content": "", "tool_calls": [CALL("prepare_booking", treatment="lip", date="2026-12-24", time="16:00", name="Maya Osei", email="maya.osei@example.com", phone="07700 900123")]},
        {"role": "tool", "content": "BOOKED. The reference is HSC-7Q2K."}],
    "a hand-over": [SYSTEM,
        {"role": "user", "content": "I'm pregnant, is it ok to have anti-wrinkle injections?"},
        {"role": "assistant", "content": "", "tool_calls": [CALL("hand_to_person", reason="Pregnant client asking whether anti-wrinkle is safe")]},
        {"role": "tool", "content": "Passed to the team."},
        {"role": "assistant", "content": "That's one for the clinic team, so I've passed it on."},
        {"role": "user", "content": "thanks"}],
}

if __name__ == "__main__":
    from transformers import AutoTokenizer
    from assistant import TOOLS
    folder = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "models", "qwen3-4b")
    tokenizer = AutoTokenizer.from_pretrained(folder)
    if tokenizer.chat_template != open(TEMPLATE, encoding="utf-8", newline="").read():
        print(f"NOTE: {folder} carries a different chat template from {TEMPLATE}. The comparison below decides whether it matters.")
    template, failed = load_template(), 0
    for name, messages in CONVERSATIONS.items():
        theirs = tokenizer.apply_chat_template(messages, tools=TOOLS, add_generation_prompt=True, enable_thinking=False, tokenize=False)
        ours = render(messages, template)
        if ours == theirs: print(f"  same  {name} ({len(ours)} characters, {len(tokenizer.encode(ours, add_special_tokens=False))} tokens)")
        else:
            failed += 1; i = next((i for i, (a, b) in enumerate(zip(ours, theirs)) if a != b), min(len(ours), len(theirs)))
            print(f"  DIFFERENT  {name}, from character {i}:\n    ours:   {ours[i - 40:i + 60]!r}\n    theirs: {theirs[i - 40:i + 60]!r}")
    print("All identical." if not failed else f"{failed} different. Do not deploy until this passes.")
    sys.exit(1 if failed else 0)
