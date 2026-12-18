# Serving the tuned model with llama.cpp

On this Mac the assistant runs with MLX. The live server is an ordinary Linux machine with no graphics card, and MLX
doesn't run there. So the tuned model is turned into a single **GGUF** file and served by **llama.cpp**. These notes
explain each step well enough for you to defend it in an interview.

## The words

- **GGUF** is llama.cpp's file format. One file holds everything needed to run the model: the numbers (weights), the
  tokenizer, the chat template and the model's shape. Nothing else has to be copied to the server.
- **Quantisation** stores each number in fewer bits. The original model uses 16 bits for each of its 4 billion
  numbers (8 GB). **Q4_K_M** uses about 4.5 bits on average (about 2.5 GB). "K" means the numbers are grouped in
  blocks, each with its own scale. "M" (medium) keeps a few sensitive tensors at higher precision, such as the
  embeddings (6 bits).
- **Why it gets faster too.** To write each word, a processor reads every weight from memory once. Speed is limited by
  how fast it can read memory, not by the maths. A file a quarter of the size is read roughly four times faster.
- **Why llama.cpp.** It is the standard engine for running open models on ordinary processors: one C++ program with
  no Python and no graphics card needed. It also gives you an HTTP server, `llama-server`.

## The route, and the decision behind it

`export_gguf.sh` does three steps: **fuse** the LoRA adapter into the model, **convert** to a 16-bit GGUF, then
**quantise** to Q4_K_M.

You trained the adapter on the 4-bit MLX download. When fusing, the question is which copy of the model to add it to:

| Route | Extra download | Rounding |
|---|---|---|
| `--base hf` (default): add it to the **original 16-bit** Qwen3 weights | 8 GB (4B) or 3.4 GB (1.7B), once | Once, to Q4_K_M |
| `--base mlx`: add it to **your 4-bit download**, expanded back to 16 bits | None | Twice: MLX's 4 bits, then Q4_K_M |

I measured the two routes on Qwen3-0.6B, using 80 chunks of English text. The test compares each compressed copy
with the original 16-bit model: how far apart their word predictions are (KL divergence), and how often both pick the
same top word.

| Copy of the untuned 0.6B | Difference (mean KL) | Same top word |
|---|---|---|
| Original 16-bit, then Q4_K_M (`--base hf`) | **0.105** | **83.0%** |
| MLX 4-bit, then Q4_K_M (`--base mlx`) | 0.286 | 72.8% |
| MLX 4-bit, then Q8_0 | 0.227 | 75.0% |

Rounding twice drifts about **2.7 times further** than rounding once. Moving to 8 bits barely helps, which shows that
most of the loss is already in the MLX 4-bit copy. Bigger models lose less from compression than a 0.6B, so the gap
will be smaller for the 4B, but the order won't change. **So the default is `--base hf`.**

Training on a compressed model and then adding the adapter to the full-precision one is the usual QLoRA practice. The
adapter is a small correction to each layer, and the full-precision layer is what the 4-bit one approximated.

Run `check.py` on the GGUF as well (below). The number that counts is your test score on the file you deploy.

## The commands

One-off setup on the Mac. Homebrew gives `llama-quantize` and `llama-server`. The script fetches llama.cpp's Python
converter from the same version on first use, into `~/.cache/booking-assistant` (about 1 GB, because it needs PyTorch).

    brew install llama.cpp

Export the tuned model, and the untuned one to compare against:

    serving/export_gguf.sh                          # writes fused/qwen3-4b-adapter-hf-Q4_K_M.gguf
    serving/export_gguf.sh --no-adapter             # fused/qwen3-4b-untuned-hf-Q4_K_M.gguf

For the 1.7B model: `serving/export_gguf.sh --model models/qwen3-1.7b --adapter adapter-1.7b`.

Test it on the Mac exactly as the server will run it:

    llama-server -m fused/qwen3-4b-adapter-hf-Q4_K_M.gguf --host 127.0.0.1 --port 8080 -c 8192 -np 1 &
    .venv/bin/python serving/check_template.py      # the prompt layout is identical (see below)
    .venv/bin/python check.py --llama               # your test cases, on the GGUF
    kill %1

Add `-ngl 0 -t 4` to `llama-server` to run on the processor only, which is closer to the server's speed.

Versions used: llama.cpp 1.2.0 from Homebrew (build 13368, commit `7b923e60a`). The converter comes from the same
commit, with transformers 4.57.6, torch 2.11.0 and numpy 2.2.6, as llama.cpp's own requirements file pins them.
mlx-lm 0.32.2. **Build the server's llama.cpp from the same commit.** The original weights are pinned too: Qwen/Qwen3-4B
`1cfa9a72`, Qwen/Qwen3-1.7B `70d244cc`. Both are Apache 2.0.

## The chat template must not change by a single character

The model learned one exact layout: `<|im_start|>` markers, the tool list in `<tools>` tags, tool calls in
`<tool_call>` tags, and an empty `<think></think>` block when thinking is switched off. On the server, `llama_model.py`
builds that text itself from `qwen3_chat_template.jinja` and sends finished text to llama.cpp's `/completion`.
llama.cpp's own chat formatting isn't used, so nothing can change the layout in between.

`qwen3_chat_template.jinja` is copied unchanged from `tokenizer_config.json` in mlx-community/Qwen3-4B-4bit at
revision `4dcb3d10`. That is the file your model uses, and it is the template of the original Qwen/Qwen3-4B (Apache
2.0). There are no comments in it, because a comment would change the prompt. Its SHA-256 is
`87a2728cb8dc9fe424d624542f6060ec05a1d285ebbec578bb078900e33396b5`.

`check_template.py` proves this. It builds conversations shaped like the real ones: tools, a refusal, two tool calls
at once, a hand-over, £ signs and accented names. It then compares our text with the tokenizer's own
`apply_chat_template`. All six were identical, character for character, and so were MLX's token numbers.

Two more things were checked against a running `llama-server`:

- **Special markers stay single tokens.** `<|im_start|>user` reads as two tokens (151644, 872), not as seven pieces of
  ordinary text.
- **Token counts match.** A full prompt came to 585 tokens on the server and 585 in transformers.

The trainer uses the same template too. Each training example ends with an assistant reply, and the template writes
the same empty `<think></think>` block before the last reply as it does at the end of a live prompt. So what the model
saw in training is what it sees in use.

## Server settings for 4 CPUs and 8 GB

    llama-server -m /srv/assistant/model.gguf --host 127.0.0.1 --port 8080 -c 8192 -np 2 -t 4

| Flag | Why |
|---|---|
| `--host 127.0.0.1` | Only programs on the same machine can reach it. The public talks to the web app, never to the model directly |
| `-c 8192` | Total conversation memory in tokens. Instructions and tools come to about 650 tokens, and a long booking chat stays under 3,000 |
| `-np 2` | Two conversations can be answered at once, each with half of `-c` (4,096 tokens). Writing on a processor is limited by memory reads, so a second conversation costs little extra |
| `-t 4` | One thread for each CPU |
| `cache_prompt` (set in `llama_model.py`) | Each slot keeps what it has already read. The instructions and the conversation so far aren't read again: only the newest message is |

**Memory.** The 4B Q4_K_M file is about 2.5 GB. Conversation memory for Qwen3-4B costs 2 (key and value) × 36 layers
× 8 KV heads × 128 × 2 bytes ≈ 0.14 MB a token, so 8,192 tokens take about 1.2 GB. That's about 4 GB in all, which
leaves room for the web app and the clinic server on 8 GB. The 1.7B is about 1.1 GB plus 0.9 GB.

## Measured speed

Qwen3-0.6B Q4_K_M on this M1 is the stand-in until your own model is exported.

| Qwen3-0.6B Q4_K_M | Reading the prompt | Writing the reply |
|---|---|---|
| M1 graphics (Metal) | 1,472 tokens/s | 80 tokens/s |
| M1, 4 CPU threads only (`-ngl 0 -t 4`) | 237 tokens/s | 39 tokens/s |

Prompt caching does most of the work. After the first message, each request read only the **new** tokens (one in the
test), not the 947 before them. So a whole reply costs only the time to write it, plus a fraction of a second.

A 4B model has about 6 to 7 times as many numbers to read for each word, so expect roughly that many times slower.
Measure it for real with `check.py --llama` on the server before choosing between the 4B and the 1.7B. If the test
scores are close, the 1.7B will feel far quicker to visitors.

## When something goes wrong

- **`check_template.py` reports DIFFERENT.** Don't deploy. The tokenizer in your model folder has a different template
  from `qwen3_chat_template.jinja`. Copy its `chat_template` across and rerun the check.
- **`llama.cpp refused the request (400): ... exceeds the available context size`.** The conversation is longer than
  one slot holds. Raise `-c`, or end very long chats.
- **The tuned GGUF scores worse than tuning did in MLX.** Compare it with the untuned GGUF (`--no-adapter`) on the same
  test. If both dropped by a similar amount, the cause is compression: try `--quant Q5_K_M` or `Q8_0`. If only the
  tuned one dropped, check that the fuse step found your adapter.
