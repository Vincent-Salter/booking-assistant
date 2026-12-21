# Booking assistant on a self-hosted open-weight model

**Runs on your own computer.** It was shown at pivix.app until December 2026; that address now hosts a different project. To try it, see [Run it on a Mac](#run-it-on-a-mac).

A chat assistant that takes appointments for **Hollin Skin Clinic**, a clinic made up for this demo. It runs on
**Qwen3-4B**, an open-weight model, served by llama.cpp on a small 4-vCPU server with no GPU. No model API is
called when a visitor chats.

The idea behind it: **the model proposes, the code decides.** A 4-billion-parameter model gets dates, names and
rules wrong some of the time, so everything it asks to do goes through code that checks it against the real diary.
Nothing is booked until a person confirms.

## How it works

```
visitor ── web.py ── Conversation (assistant.py) ──── model: Qwen3-4B (llama.cpp, or MLX on a Mac)
                          │
                          ├── find_times ──────── clinic server (Node + SQLite): the real diary
                          ├── prepare_booking ─── checked, then shown to the visitor to confirm
                          └── hand_to_person ──── medical questions, complaints, anything off-script
```

Each message runs through a loop:
1. The model gets the whole conversation: the instructions, the tool list, the messages so far and the tools'
   results. The model is stateless, so the harness keeps the conversation and sends all of it every turn.
2. The model either replies in words or asks for a tool.
3. The code checks the request, runs it, adds the result to the conversation, and asks the model again.

**The guards** (in `assistant.py`):
- **Made-up details are refused.** A booking is refused if its name, email or phone number wasn't actually given
  by the client.
- **Urgent messages skip the model.** Messages such as "my throat is swelling" get a fixed safety reply straight
  away.
- **False "booked" claims are caught.** If the model says something is booked and the diary says it isn't, the
  code flags it.
- **Bookings need a person's yes.** The model can only prepare a booking; it goes into the diary after the
  visitor clicks yes.
- **Runaway output is stopped.** The code limits how many tool calls one reply can make, how many steps a reply
  can take, and how long a reply can be.
- **Dates are worked out by code.** `dates.py` turns "next Thursday" into a date, because small models are
  unreliable at calendar arithmetic.

## Results so far

Measured with `check.py` on 30 test cases: each case is a scripted conversation, and the score comes from what
actually ended up in the diary.

| Model | Passed | Likely range (95% Wilson interval) |
|---|---|---|
| Qwen3-4B as downloaded (MLX, 4-bit, on a MacBook) | 21 of 30 | 52% to 83% |

Of the 9 failures, 5 were questions that should have been handed to a person. The others:
- a false "booked" claim;
- two relative dates ("a week on Friday" and "two weeks from today");
- a request for a discount.

The full transcript is in
[`results/baseline-4b-untuned.txt`](results/baseline-4b-untuned.txt).

**Tuning is in progress**: LoRA fine-tuning with MLX on example conversations. The examples are drafted by the
open model itself, then corrected by hand. The tuned model will be measured on the same 30 cases and the table
updated.

Claude is used only as a yardstick (`check.py --claude`). Anthropic's Usage Policy doesn't allow training a model
on Claude's outputs, so it never writes training data here.

## Files

| File | What it is |
|---|---|
| `assistant.py` | The harness: tools, guards and the loop |
| `instructions.txt` | The system prompt |
| `dates.py` | Relative dates ("next Thursday", "a week on Friday") turned into real dates |
| `test_cases.py`, `check.py` | The 30 test cases and the program that scores them |
| `draft_conversations.py`, `make_training_data.py` | Draft training conversations with the open model, then turn the corrected ones into LoRA training data |
| `clinic_server/` | The clinic's diary: a small Node server using SQLite (`node:sqlite`) |
| `llama_model.py`, `serving/` | Talking to llama.cpp, and exporting a tuned model to GGUF |
| `web.py`, `site/` | The public demo: one conversation per visitor, rate limits, no frameworks |
| `deploy/` | Server set-up: Caddy (HTTPS), systemd, llama-server |
| `GUIDE.md` | Step-by-step notes for running, testing and tuning it yourself |

## Run it on a Mac

Needs Python 3.11 or newer, Node 24 or newer (for its built-in SQLite), and an Apple-silicon Mac (for MLX).

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python chat.py --show      # talk to it in Terminal, seeing each tool call
.venv/bin/python check.py            # run the 30 test cases
```

[`GUIDE.md`](GUIDE.md) Part 1 covers downloading the model. To try the web page without a model, run
`.venv/bin/python web.py --fake` and open http://127.0.0.1:8000.

---

Built by [Vincent Salter](https://github.com/Vincent-Salter).
