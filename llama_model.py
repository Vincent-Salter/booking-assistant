"""The same model, served by llama.cpp instead of MLX. This is how it runs on the live server.

WHY A SECOND WAY TO RUN IT. MLX only runs on Apple chips, and the server is an ordinary Linux machine with no graphics
card. llama.cpp runs a GGUF file (one file holding the model's numbers, compressed) quickly on ordinary processors.
serving/export_gguf.sh makes that file from your tuned model; serving/README.md explains the whole route.

THE ONE THING THAT MUST NOT CHANGE. The model was trained on conversations laid out by its "chat template": special
markers such as <|im_start|>, the tool list, and where tool calls go. If the server lays the conversation out even one
character differently, the model is reading something it was never trained on. So we do not let llama.cpp lay it out
for us. We build the exact text here, from the very template the training used, and send llama.cpp finished text.
serving/check_template.py proves our text is identical to what MLX and the trainer produce."""
import json, os, time, urllib.error, urllib.request
from datetime import datetime
import settings
from assistant import TOOLS

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(HERE, "serving", "qwen3_chat_template.jinja")
END_OF_TURN = "<|im_end|>"          # the marker Qwen writes when its reply is finished


def load_template(path=TEMPLATE):
    """Compiles the chat template the same way the transformers library does, so the text comes out identical."""
    import jinja2
    from jinja2.sandbox import ImmutableSandboxedEnvironment

    def raise_exception(message): raise jinja2.exceptions.TemplateError(message)

    def tojson(x, ensure_ascii=False, indent=None, separators=None, sort_keys=False):
        # Jinja's own tojson escapes characters such as < and &, which would change the text. transformers uses plain
        # json.dumps instead, keeping accented letters and £ as they are. We must do the same.
        return json.dumps(x, ensure_ascii=ensure_ascii, indent=indent, separators=separators, sort_keys=sort_keys)

    # trim_blocks and lstrip_blocks remove the line breaks and spaces around {% ... %} tags. Without them the
    # template's own indentation would end up in the prompt.
    env = ImmutableSandboxedEnvironment(trim_blocks=True, lstrip_blocks=True, extensions=["jinja2.ext.loopcontrols"])
    env.filters["tojson"] = tojson
    env.globals["raise_exception"] = raise_exception
    env.globals["strftime_now"] = lambda fmt: datetime.now().strftime(fmt)
    with open(path, encoding="utf-8", newline="") as f: return env.from_string(f.read())


def render(messages, template=None):
    """The exact text the model reads: the conversation so far, then the start of its own reply.
    enable_thinking=False matches assistant.py: no long private reasoning before each answer."""
    return (template or load_template()).render(messages=messages, tools=TOOLS, add_generation_prompt=True, enable_thinking=False)


class LlamaModel:
    def __init__(self, url="http://127.0.0.1:8080", wait=300):
        """wait: seconds to wait for the server to finish loading the model. On the live server the web app can start
        before llama.cpp has read the 2.5 GB file, so we wait for it rather than give up."""
        self.url = url.rstrip("/")
        self.template = load_template()
        self.label = f"GGUF model served by llama.cpp at {self.url}"
        deadline, said = time.time() + wait, False
        while True:
            try:
                with urllib.request.urlopen(self.url + "/health", timeout=5) as r: json.load(r); break     # 200: ready
            except OSError as e:     # 503 while the model is loading, or no answer at all while the server starts
                if time.time() > deadline:
                    raise SystemExit(f"No llama.cpp server ready at {self.url} after {wait} seconds ({e}). Start one first: see serving/README.md")
                if not said: print(f"Waiting for the llama.cpp server at {self.url} to be ready...", flush=True); said = True
                time.sleep(2)

    def reply(self, messages):
        body = {
            "prompt": render(messages, self.template),
            "n_predict": settings.MAX_REPLY_TOKENS,
            "temperature": settings.TEMPERATURE,
            "stop": [END_OF_TURN],
            # The instructions and tool list are the same at the start of every request. cache_prompt lets the
            # server keep its work on that shared start and only read the new part: the KV cache from Day 5.
            "cache_prompt": True,
        }
        request = urllib.request.Request(self.url + "/completion", json.dumps(body).encode(), {"Content-Type": "application/json"})
        for attempt in range(30):
            try:
                with urllib.request.urlopen(request, timeout=300) as r: return json.load(r)["content"].strip()
            except urllib.error.HTTPError as e:
                # 503 means "still loading the model" (for example just after a restart): wait and try again.
                if e.code == 503 and attempt < 29: time.sleep(2); continue
                # Anything else is a real refusal, most often a conversation longer than the server's context size.
                try: reason = json.load(e)["error"]["message"]
                except (ValueError, KeyError, TypeError): reason = e.reason
                raise RuntimeError(f"llama.cpp refused the request ({e.code}): {reason}") from None
