#!/bin/bash
# Turns your tuned model into ONE GGUF file that llama.cpp can run on the server. Run it from the project folder:
#
#   serving/export_gguf.sh                         your adapter, fused into the original Qwen3-4B (recommended)
#   serving/export_gguf.sh --no-adapter            the model exactly as downloaded, to compare against
#   serving/export_gguf.sh --base mlx              use your 4-bit download instead: no 8 GB download, slightly worse
#   serving/export_gguf.sh --model models/qwen3-1.7b --adapter adapter-1.7b     the same for the smaller model
#   serving/export_gguf.sh --quant Q8_0            bigger and slower, but closer to the original numbers
#
# The steps, and why (serving/README.md has more):
#   1. FUSE. The adapter is two small matrices beside each tuned layer. Fusing adds them into the layer itself, so the
#      result is one ordinary model that any tool can read, with nothing extra to load.
#   2. CONVERT. llama.cpp's converter writes that model as a GGUF file at 16 bits a number.
#   3. QUANTISE. llama-quantize squeezes it to about 4.5 bits a number (Q4_K_M): roughly a quarter of the size, and
#      much faster on a processor, because speed there is limited by how fast the numbers can be read from memory.
set -euo pipefail
cd "$(dirname "$0")/.."

MODEL=models/qwen3-4b ADAPTER=adapter BASE=hf QUANT=Q4_K_M NAME="" KEEP=no
while [ $# -gt 0 ]; do
  case "$1" in
    --model) MODEL="$2"; shift 2 ;;
    --adapter) ADAPTER="$2"; shift 2 ;;
    --no-adapter) ADAPTER=""; shift ;;
    --base) BASE="$2"; shift 2 ;;            # hf: the original 16-bit weights. mlx: your 4-bit download
    --hf-repo) HF_REPO="$2"; shift 2 ;;
    --quant) QUANT="$2"; shift 2 ;;
    --name) NAME="$2"; shift 2 ;;
    --keep) KEEP=yes; shift ;;               # keep the large in-between files (useful when exporting several times)
    *) echo "Unknown option $1. See the top of this file."; exit 1 ;;
  esac
done

# The original 16-bit model behind each 4-bit download, pinned to one exact version so it can't change under you.
case "$(basename "$MODEL")" in
  qwen3-4b)   : "${HF_REPO:=Qwen/Qwen3-4B}";   : "${HF_REV:=1cfa9a7208912126459214e8b04321603b3df60c}" ;;
  qwen3-1.7b) : "${HF_REPO:=Qwen/Qwen3-1.7B}"; : "${HF_REV:=70d244cc86ccca08cf5af4e1e306ecf908b1ad5e}" ;;
  qwen3-0.6b) : "${HF_REPO:=Qwen/Qwen3-0.6B}"; : "${HF_REV:=c1899de289a04d12100db370d81485cdf75e47ca}" ;;
esac
: "${HF_REV:=main}"
[ "$BASE" = hf ] && [ -z "${HF_REPO:-}" ] && { echo "Which original model is $MODEL made from? Pass --hf-repo, or use --base mlx."; exit 1; }
[ -d "$MODEL" ] || { echo "No model at $MODEL. Download it first (GUIDE.md, part 1)."; exit 1; }
[ -z "$ADAPTER" ] || [ -f "$ADAPTER/adapters.safetensors" ] || { echo "No adapter at $ADAPTER. Tune first (GUIDE.md, part 6), or pass --no-adapter."; exit 1; }

PY=${PY:-.venv/bin/python}; BIN=$(dirname "$PY")
NAME=${NAME:-$(basename "$MODEL")-$([ -n "$ADAPTER" ] && echo "$(basename "$ADAPTER")" || echo untuned)-$BASE}
WORK=fused/$NAME; OUT=fused/$NAME-$QUANT.gguf
mkdir -p fused

# ---- the llama.cpp tools. Homebrew gives llama-quantize and llama-server, but not the Python converter, so we fetch
# the converter from the same llama.cpp version and give it its own Python environment (it needs PyTorch).
command -v llama-quantize >/dev/null || { echo "Install llama.cpp first:  brew install llama.cpp"; exit 1; }
LLAMA_COMMIT=7b923e60af99239b876f33c192b736623ab573cf        # the version Homebrew installed when this was written (1.2.0)
TOOLS=${TOOLS_DIR:-$HOME/.cache/booking-assistant/llama.cpp-$LLAMA_COMMIT}
if [ ! -f "$TOOLS/.ready" ]; then
  echo "== One-off setup: fetching llama.cpp's converter into $TOOLS (about 1 GB with PyTorch)"
  rm -rf "$TOOLS"; mkdir -p "$(dirname "$TOOLS")"
  git clone -q --filter=blob:none --no-checkout https://github.com/ggml-org/llama.cpp.git "$TOOLS/src"
  git -C "$TOOLS/src" checkout -q "$LLAMA_COMMIT"
  python3 -m venv "$TOOLS/venv"
  "$TOOLS/venv/bin/pip" install -q -r "$TOOLS/src/requirements/requirements-convert_hf_to_gguf.txt"
  "$TOOLS/venv/bin/pip" install -q "$TOOLS/src/gguf-py"
  touch "$TOOLS/.ready"
fi
llama-quantize --version 2>&1 | grep -q "${LLAMA_COMMIT:0:9}" || echo "note: your Homebrew llama.cpp is a different version from the converter. That is normally fine."

# ---- room on the disk. The 16-bit copies are big: about 2 bytes for each of the model's numbers, made up to three times.
need=$(( $(du -sk "$MODEL" | cut -f1) * 4 * 3 / 1024 / 1024 + 3 ))        # GB, from the 4-bit download's size
free=$(( $(df -k . | awk 'NR==2 {print $4}') / 1024 / 1024 ))
[ "$free" -ge "$need" ] || { echo "About $need GB of free space is needed, and there is $free GB. Free some, or try --base mlx."; exit 1; }

# ---- 1. fuse (or, with no adapter, just get a 16-bit copy)
rm -rf "$WORK-fused"
if [ "$BASE" = hf ]; then
  ORIGINAL=fused/$(basename "$HF_REPO")-original
  if [ ! -f "$ORIGINAL/config.json" ]; then
    echo "== Downloading the original $HF_REPO (16-bit) at $HF_REV"
    "$BIN/hf" download "$HF_REPO" --revision "$HF_REV" --local-dir "$ORIGINAL"
  fi
  if [ -n "$ADAPTER" ]; then
    echo "== Fusing $ADAPTER into the original $HF_REPO"
    "$BIN/mlx_lm.fuse" --model "$ORIGINAL" --adapter-path "$ADAPTER" --save-path "$WORK-fused"
  else
    SRC=$ORIGINAL
  fi
else
  if [ -n "$ADAPTER" ]; then
    echo "== Fusing $ADAPTER into $MODEL and undoing its 4-bit compression"
    "$BIN/mlx_lm.fuse" --model "$MODEL" --adapter-path "$ADAPTER" --save-path "$WORK-fused" --dequantize
  else
    echo "== Undoing the 4-bit compression of $MODEL"
    "$BIN/mlx_lm.convert" --hf-path "$MODEL" --mlx-path "$WORK-fused" --dequantize
  fi
fi
SRC=${SRC:-$WORK-fused}
# mlx-lm saves the tokenizer files in the newer transformers 5 layout, which the converter's older transformers can't
# read. The tokenizer is not changed by tuning, so we put back the files from the model we started from.
if [ "$SRC" = "$WORK-fused" ]; then
  FROM=$([ "$BASE" = hf ] && echo "$ORIGINAL" || echo "$MODEL")
  rm -f "$SRC/chat_template.jinja"
  for f in tokenizer.json tokenizer_config.json vocab.json merges.txt special_tokens_map.json added_tokens.json; do
    [ -f "$FROM/$f" ] && cp "$FROM/$f" "$SRC/$f"
  done
fi

# ---- 2. convert to GGUF at 16 bits. bf16 keeps the original number range, so no value can overflow.
echo "== Converting $SRC to GGUF"
"$TOOLS/venv/bin/python" "$TOOLS/src/convert_hf_to_gguf.py" "$SRC" --outtype bf16 --outfile "$WORK-bf16.gguf"
[ "$KEEP" = yes ] || rm -rf "$WORK-fused"

# ---- 3. quantise
echo "== Quantising to $QUANT"
llama-quantize "$WORK-bf16.gguf" "$OUT" "$QUANT" > "$WORK-$QUANT-quantize.log" 2>&1 || { tail -20 "$WORK-$QUANT-quantize.log"; exit 1; }
[ "$KEEP" = yes ] || rm -f "$WORK-bf16.gguf"
[ "$KEEP" = yes ] || [ "$BASE" != hf ] || [ -z "$ADAPTER" ] || echo "(The original download stays in $ORIGINAL for next time. Delete it to get the space back.)"

echo
echo "Done: $OUT ($(du -h "$OUT" | cut -f1))"
echo "Try it on this Mac:"
echo "  llama-server -m $OUT --host 127.0.0.1 --port 8080 -c 8192 -np 1 &"
echo "  .venv/bin/python check.py --llama"
