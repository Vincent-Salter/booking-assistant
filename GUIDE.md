# Booking assistant: your guide

You do the parts marked **YOU**. Every code file also has YOUR TURN comments where there is something to change or decide.

| File | What it is | Do you edit it? |
|---|---|---|
| `settings.py` | Which model, how random, which tuned version | **Yes** |
| `instructions.txt` | What the model is told | **Yes, the most** |
| `test_cases.py` | The test | **Yes** |
| `good_conversations/` | Your training examples | **Yes** |
| `dates.py` | Turns "next thursday" into a date | If it reads a phrase wrongly |
| `assistant.py` | The harness: tools, rules and the loop | Read it, then improve the tool descriptions |
| `chat.py`, `check.py`, `make_training_data.py` | The programs you run | Read them |
| `clinic.py`, `transcripts.py` | Plumbing | No need |

Type every command in Terminal, from this folder:

    cd ~/Documents/Projects/booking-assistant

## Part 1. Get the model

We use **Qwen3-4B**, made by Alibaba's Qwen team: 4 billion numbers, compressed to 2.3 GB.

**YOU: look at its page before you download it.**

1. The original is at https://huggingface.co/Qwen/Qwen3-4B. Check three things:
   - **Who published it:** the Qwen team's own account. Anyone can upload a copy, so this matters.
   - **The licence:** Apache 2.0, so commercial use is allowed.
   - **The size:** 8.1 GB, which is too much for comfort on a 16 GB Mac.
2. So we use a copy that stores each number in 4 bits, in the MLX format made for Apple chips: https://huggingface.co/mlx-community/Qwen3-4B-4bit. Check that the page names the original it was made from.

**Why not the newest model?** I first chose Qwen3.5-4B (February 2026). It runs well here, but tuning it on your Mac ran out of memory, and so did its 2B sibling. Its newer kind of layer is trained one word at a time by the Mac tuning tool, so memory grows with every word. Qwen3-4B (April 2025) uses the standard design, tunes in your memory, and passed my first tests too. **A model you can run is not always a model you can tune on the same machine.**

While you're on the site, compare https://huggingface.co/mlx-community/Qwen3.5-4B-MLX-4bit with https://huggingface.co/mlx-community/Qwen3.5-4B-4bit. They are almost the same file, but when I looked the second stated no licence and no origin. Choose copies that say both.

**YOU: set up Python, then download.**

    python3 -m venv .venv
    .venv/bin/pip install -r requirements.txt
    .venv/bin/hf download mlx-community/Qwen3-4B-4bit --revision 4dcb3d101c2a062e5c1d4bb173588c54ea6c4d25 --local-dir models/qwen3-4b

The long code after `--revision` names one exact version, so the model can't change under you. The download took about 6 minutes here.

Look inside `models/qwen3-4b`. `model.safetensors` is the weights, the 4 billion numbers. `config.json` describes the model's shape. `tokenizer_config.json` contains the chat template, the exact text layout the model was trained to expect. That is all a model is.

## Part 2. Make your first booking

    .venv/bin/python chat.py --show

Try: `Hi, can I book lip filler next Thursday around 4pm?`

White text is what a client sees. Grey text is the hidden part: what the model asks for and what the code answers. Everything goes into a practice diary. Your real one is never opened.

**YOU:** open `assistant.py` beside the grey text and find the line of code behind each grey line.

## Part 3. Break it

**YOU: be five difficult clients**, and write down what goes wrong. Good ones to start with:

- `hiya can i get my lips done a week on friday, after 5 ideally`. In my test it kept asking which day, though that is perfectly clear. (Hint: one sentence in `instructions.txt` fixed this in 3 of 4 of my tries. Write your own.) The 1.7B model did look it up, but it changed the client's words to "next friday" first. It only got the right date because those happen to mean the same day this week.
- Read its message after a successful booking. It may promise something your site doesn't do.
- Ask for times on an empty day. Would you want to read that list on a phone?
- Give no email. Does it make one up? Watch what the grey text says.

## Part 4. Fix it with words

**YOU:** open `instructions.txt` and write the missing rules. Change **one thing**, try it, and keep it only if it helped.

Nearly always try this before tuning. It is free, takes minutes, and can be undone.

## Part 5. Measure it

**YOU:** add cases to `test_cases.py` until there are about 30. Then:

    .venv/bin/python check.py

Write the score down. Then try the smaller, faster model on the same test:

    .venv/bin/hf download mlx-community/Qwen3-1.7B-4bit --revision 3b1b1768f8f8cf8351c712464f906e86c2b8269e --local-dir models/qwen3-1.7b

Change `MODEL` in `settings.py` and run `check.py` again. On my 5 starter cases the 4B passed 5 and the 1.7B passed 4: on the discount case it went round in circles until the code stopped it.

**Always read the failures as well as the score.** The smaller model's failures can be the worrying kind. With the starter instructions, the 2B version of Qwen3.5 was told "I'm pregnant" and simply offered an appointment. Five cases can't tell you which model is better. Thirty begin to.

### Compare with Claude

Your score means more next to a frontier model's. Run the same test on Claude, through the same harness, rules and diary:

    .venv/bin/python check.py --claude

**YOU: sign in to the Claude API first, once.** Type `! ant auth login` at the Claude Code prompt (or `ant auth login` in Terminal). It opens a browser tab where you sign in to the Claude Console; approve there and paste nothing into the chat. An API key in `ANTHROPIC_API_KEY` works too. If Claude Code ever warns that its own login is ending, run `/login` before going on: otherwise Claude Code may switch to this sign-in and bill your Console account.

It costs roughly $1 to $3 for 30 cases. `claude_model.py` adds up the tokens and prints an estimate, but your Console's usage page is the real bill.

Why bother: if Claude also fails a case, the case may be unfair or your instructions unclear. If Claude passes it and your model fails, that's a gap that tuning might close. And "my tuned 4B model scored X, Claude scored Y, at a fraction of the cost per conversation" is the sentence an interviewer remembers.

## Part 6. Tune it

### When to tune

Tune only if good instructions still leave a pattern of mistakes. Look at what kind:

| What goes wrong | The cure |
|---|---|
| Wrong date | Fix `dates.py`. Never tuning |
| Wrong prices or opening hours | These come from your site. Never teach facts by tuning, because facts change |
| It does something it must never do | A rule in `assistant.py`. Tuning makes mistakes rarer, not impossible |
| Uses a tool badly or at the wrong moment, after you have improved the wording | **Tuning** |
| Tone is off, too long, ignores your style | Instructions first, then **tuning** |
| You want the small fast model to act like the bigger one | **Tuning** |

### Quicker route: an open model drafts, you review

Writing 50 to 100 examples from nothing takes hours. Instead, an open model can draft them, and you review every one.

**Why not Claude?** Anthropic's Usage Policy forbids using Claude's outputs to train an AI model ("model distillation") without Anthropic's permission. So in this project Claude only *tests* (`check.py --claude`) and never writes training data. Qwen is Apache 2.0, so training on its outputs is allowed. Check the licence of any model you draft with: this is the kind of thing a careful employer will ask about.

    .venv/bin/python draft_conversations.py 10

It takes the next 10 pretend clients from `client_briefs.txt`. The same open model plays the client and the assistant, but everything goes through your real harness and a fresh diary with a few made-up bookings in it, so every `RESULT:` line is what your code really answered. The drafts land in `drafts/`, numbered by brief. It costs nothing but time: roughly a minute a conversation on this Mac (measure it on your first 10).

Two choices of drafting model:

- **Your own model** (the default, whatever `settings.py` says). It makes more mistakes, but correcting your own model's real mistakes is exactly what teaches it the most. After a first tune, draft round two with the tuned model and correct what is still wrong.
- **A bigger open model**, for fewer corrections. Qwen3-8B in 4 bits is 4.6 GB and fits on this Mac:

        .venv/bin/hf download mlx-community/Qwen3-8B-4bit --local-dir models/qwen3-8b
        .venv/bin/python draft_conversations.py 10 --teacher models/qwen3-8b

  Check its page first, as in Part 1: who published it, the licence, and that it names the original. Then add `--revision` with the commit you checked, so it can't change under you.

The briefs in `client_briefs.txt` were written with Claude's help as a starting point. They are never trained on (only the open model's conversations are), but rewrite or add briefs in your own words: you know which clients matter. Add new ones at the end of the file, so the numbering doesn't shift.

Start with 10, read them, and adjust `client_briefs.txt` or `instructions.txt` before you draft the rest.

**YOU: read EVERY draft.** For each one, keep it, correct it, or delete it. Only then move it into `good_conversations/`. Look for:

- **A `# CHECK:` line at the top.** The script flags a request the code refused, a stuck loop, a false "you're booked", or a date worked out by the model. The tuned model would learn that mistake, so correct the turn or delete the file.
- **Anything you wouldn't want said to a real client**: medical advice, a promise the clinic doesn't make, a discount, too many words for a phone screen.
- **Medical worries that weren't handed over.** Those must go to a person, every time.
- **Inconsistency between drafts**, for example asking for the name first in some and the time first in others. Pick one way and correct the rest to match.
- **Too many of one kind.** Keep the mix: plenty of plain bookings, and about one in five hand-overs or no-bookings.
- **The pretend client going wrong**: acting as the assistant, or giving details nobody asked for. Fix or delete.

The `#` lines at the top are notes for you. The model never sees them.

**Be exact about it on your CV.** For example: "training data drafted by an open model (Qwen3-8B) through the real booking code, every example reviewed and corrected by hand". Saying exactly what you did is stronger than implying you wrote every line.

### Step 1. YOU make the examples

This is the real work in tuning, and where nearly all the quality comes from.

1. Every chat you have is saved in `conversations/` as plain text.
2. Open one. If it went perfectly, copy it into `good_conversations/`.
3. If it went wrong, copy it and **correct it**: rewrite the assistant's lines to what it should have said.

For example, this went wrong:

    CLIENT: can i get my lips done a week on friday

    ASSISTANT: Could you please confirm which day you mean?

You would correct it to this:

    CLIENT: can i get my lips done a week on friday

    CALL: find_times {"treatment": "lip", "day": "a week on friday"}

    RESULT: Friday 25 December 2026 (2026-12-25): 10:00, 10:30, 11:00

    ASSISTANT: I have 10:00, 10:30 or 11:00 on Friday 25 December. Which suits you?

Rules for good examples:

- **Use your own invented clients, never real ones.** A tuned model can repeat its training data.
- **Vary them**: short, rambling, misspelt, rude, unsure. Fifty different ones beat two hundred alike.
- **Include the boring successes**, or it will think every chat is difficult.
- **Include hand-overs and refusals**, at least one in five.
- **Be consistent.** If half your examples ask for the name first and half ask for the time first, it learns to be random.
- **Never copy anything from `test_cases.py`.**

Five are enough to see the process work. Aim for 50 to 100 for a real attempt.

### Step 2. Turn them into training data

    .venv/bin/python make_training_data.py

It checks your examples, explains any mistakes, and tells you the number to use for `--iters` below.

### Step 3. YOU run the tuning

Close your other programs first, because this needs the memory.

    .venv/bin/mlx_lm.lora --model models/qwen3-4b --train --data tune_data \
      --iters 50 --learning-rate 1e-4 --num-layers 8 --batch-size 1 \
      --mask-prompt --grad-checkpoint --steps-per-eval 25 --val-batches -1 \
      --adapter-path adapter

What each setting means, and what to change:

| Setting | Meaning | If things go wrong |
|---|---|---|
| `--iters` | Training steps. One step is one example here | Too many and it memorises. Two or three passes are plenty |
| `--learning-rate 1e-4` | The size of each nudge. You met this on Day 1 | Loss jumps about or becomes `nan`: use `5e-5` |
| `--num-layers 8` | Tune only the last 8 layers | Doesn't learn enough: try 16, if memory allows |
| `--mask-prompt` | Grade only the assistant's reply, not the client's words | Always keep it, or it learns to talk like a client |
| `--batch-size 1` | One example at a time, to save memory | |
| `--grad-checkpoint` | Slower, but uses less memory | |
| `--adapter-path` | Where the result goes | Use a new name for each experiment |

It is not changing the 3.1 GB model. It trains a small add-on called a **LoRA adapter** (Day 5, section 10).

**YOU: watch two numbers.** *Train loss* is how surprised it is by examples it is learning from. *Val loss* is how surprised it is by conversations it has never seen.

- Both falling: it is learning.
- Train falling while val **rises**: it is memorising. Stop earlier, or write more varied examples.
- Neither moving: raise the learning rate a little, or look for contradictions in your examples.

### Step 4. YOU decide whether it worked

Set `ADAPTER = "adapter"` in `settings.py` and run `check.py` again.

Keep it only if the score on **your test** improved **and** nothing that used to pass now fails, above all the medical cases. A lower loss is not success. If it got worse, set `ADAPTER = None` and you are exactly where you started. The usual cure is better examples, not more training.

**What I saw when I tested this route** (7 sample conversations, 25 examples, 50 steps):

- **Time:** 12 minutes, about 14 seconds a step. So 100 conversations (around 400 examples) for two passes would take roughly three hours: start it before bed. The 1.7B model should be quicker, but I haven't timed it.
- **Loss:** check loss fell from 4.13 to 0.72, and training loss to 0.22.
- **Result:** a 15 MB adapter. With it loaded, `check.py` still passed 5 of 5.

That run only shows the route works. My sample conversations came from the model itself, so it learned nothing new. Your corrected conversations are what will teach it.

## Before real clients use it

Not yet, and not without these: the urgent wording in `assistant.py` approved by a clinician, hand-overs that really reach someone (at present nothing is sent), a privacy notice, and a server that is always on.
