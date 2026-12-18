"""Claude, through the API, in place of the local model.   python check.py --claude   python chat.py --claude

WHY THIS EXISTS. A yardstick: run the same test on a frontier model, so your tuned model's score means something.
It is never used to write training data: Anthropic's Usage Policy forbids training a model on Claude's outputs without
permission, so draft_conversations.py uses the open model instead.

It behaves exactly like Model in assistant.py: it is given the conversation and returns text, with any tool requests
written as <tool_call> blocks. So the harness, the rules and the diary are the same for both, and the comparison is fair.

Credentials: run `ant auth login` once, or set ANTHROPIC_API_KEY. This file never sees or stores a key."""
import json
import anthropic
from assistant import TOOLS

CLAUDE_MODEL = "claude-opus-5-5"
CLAUDE_EFFORT = "medium"        # how hard it thinks before answering: low, medium, high. Booking is not hard.
MAX_TOKENS = 4000               # its private thinking counts towards this, so leave room

# Dollars per million tokens, for the running cost estimate. Check https://claude.com/pricing before trusting it.
PRICE = {"input": 4.00, "output": 20.00, "cache_read": 0.20, "cache_write": 5.00}

# The same tool descriptions the local model sees, in the shape the Claude API expects.
API_TOOLS = [{"name": t["function"]["name"], "description": t["function"]["description"], "input_schema": t["function"]["parameters"]} for t in TOOLS]


class ClaudeModel:
    def __init__(self, client=None, effort=CLAUDE_EFFORT):
        self.client = client or anthropic.Anthropic()          # finds `ant auth login` or ANTHROPIC_API_KEY by itself
        self.effort = effort
        self.label = f"Claude {CLAUDE_MODEL} (effort {effort}), through the API"
        self.used = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0, "calls": 0}
        self._conversation, self._raw = None, {}

    def call(self, **request):
        """One request to the API, with the settings every request here shares. Also used by draft_conversations.py."""
        try:
            response = self.client.beta.messages.create(
                model=CLAUDE_MODEL, max_tokens=MAX_TOKENS,
                # If a safety check declines the request, the API retries it on the model Anthropic recommends, instead of failing.
                betas=["server-side-fallback-2026-07-01"], fallbacks="default",
                output_config={"effort": request.pop("effort", self.effort)},
                cache_control={"type": "ephemeral"},           # the instructions repeat on every call, so cache them
                **request)
        except (anthropic.AuthenticationError, TypeError) as e:
            if isinstance(e, TypeError) and "authentication" not in str(e): raise
            raise SystemExit("Claude needs you to sign in first: run `ant auth login` (or set ANTHROPIC_API_KEY), then try again.")
        u = response.usage
        self.used["calls"] += 1
        self.used["input"] += u.input_tokens or 0
        self.used["output"] += u.output_tokens or 0
        self.used["cache_read"] += u.cache_read_input_tokens or 0
        self.used["cache_write"] += u.cache_creation_input_tokens or 0
        return response

    def cost(self):
        """Estimated dollars spent so far by this object."""
        return sum(self.used[k] * PRICE[k] for k in PRICE) / 1_000_000

    def usage_summary(self):
        u = self.used
        return (f"{u['calls']} calls, {u['input']:,} input + {u['cache_read']:,} cached + {u['cache_write']:,} cache-write tokens in, "
                f"{u['output']:,} out: about ${self.cost():.2f}")

    def reply(self, messages):
        # A new conversation starts with a new list. Forget the last one's raw replies.
        if messages is not self._conversation: self._conversation, self._raw = messages, {}
        response = self.call(system=messages[0]["content"], tools=API_TOOLS, messages=to_api(messages, self._raw))
        if response.stop_reason == "refusal":
            # Nothing usable came back. The harness sends this text to the client like any reply.
            return "Sorry, I can't help with that here. Please call the clinic and the team will help."
        words = "\n".join(b.text for b in response.content if b.type == "text").strip()
        calls = [b for b in response.content if b.type == "tool_use"]
        if response.stop_reason == "max_tokens" or not (words or calls):
            # Cut off mid-reply, or nothing said: a half-written tool request can't be trusted, so pass on the words only.
            return words or "Sorry, I lost my train of thought. Could you say that again?"
        # The harness will add this reply at the end of the list. Remember Claude's exact reply for that position:
        # its private thinking must be sent back unchanged next time, or the API may reject the conversation.
        self._raw[len(messages)] = [b.to_dict() for b in response.content]
        return "\n".join([words] + [f'<tool_call>\n{json.dumps({"name": c.name, "arguments": c.input}, ensure_ascii=False)}\n</tool_call>' for c in calls]).strip()


def to_api(messages, raw):
    """The harness's conversation, in the form the Claude API expects.

    Harness:  system, user, assistant (with tool_calls), tool, tool, assistant ...
    API:      user, assistant (Claude's exact reply), user (one tool_result per tool_use, matched by id) ..."""
    out, pending = [], []                                      # pending: tool_use ids still waiting for a result
    for i, m in enumerate(messages[1:], start=1):              # messages[0] is the instructions, sent as `system`
        if m["role"] == "tool":
            block = {"type": "tool_result", "tool_use_id": pending.pop(0) if pending else "missing", "content": m["content"]}
            if out and out[-1]["role"] == "user" and isinstance(out[-1]["content"], list): out[-1]["content"].append(block)
            else: out.append({"role": "user", "content": [block]})
            continue
        _close(out, pending)
        if m["role"] == "user": out.append({"role": "user", "content": m["content"]})
        elif i in raw:
            content = echo(raw[i])
            out.append({"role": "assistant", "content": content})
            pending = [b["id"] for b in content if b["type"] == "tool_use"]
        else:                                                  # a fixed reply the harness wrote itself, e.g. the 999 message
            out.append({"role": "assistant", "content": [{"type": "text", "text": m["content"] or "(no reply)"}]})
    _close(out, pending)
    return out

def _close(out, pending):
    """Every tool_use must get a result. If the harness stopped early (a hand-over), say the rest were not run."""
    if pending:
        blocks = [{"type": "tool_result", "tool_use_id": p, "content": "Not run."} for p in pending]
        if out and out[-1]["role"] == "user" and isinstance(out[-1]["content"], list): out[-1]["content"] += blocks
        else: out.append({"role": "user", "content": blocks})
        pending.clear()

def echo(content):
    """A reply as it must be sent back. Unchanged, except after a fallback: the API's rule is that thinking and tool
    requests from before the last `fallback` marker are left out, and the marker itself stays where it was."""
    last = max((i for i, b in enumerate(content) if b["type"] == "fallback"), default=-1)
    return [b for i, b in enumerate(content) if i >= last or b["type"] not in ("thinking", "redacted_thinking", "tool_use")]
