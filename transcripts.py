"""Saves conversations as plain text that you can read and correct, and reads them back for training.

CLIENT: what the client typed        ASSISTANT: what the assistant said
CALL: a tool the model asked for     RESULT: what our code answered"""
import json, re

def to_text(messages):
    out = []
    for m in messages[1:]:                                     # skip the instructions: they are added again when training
        if m["role"] == "user": out.append("CLIENT: " + m["content"])
        elif m["role"] == "tool": out.append("RESULT: " + m["content"])
        else:
            if m["content"]: out.append("ASSISTANT: " + m["content"])
            out += [f"CALL: {c['function']['name']} {json.dumps(c['function']['arguments'], ensure_ascii=False)}" for c in m.get("tool_calls", [])]
    return "\n\n".join(out) + "\n"

def from_text(text):
    messages = []
    body = "\n".join(l for l in text.split("\n") if not l.startswith("#"))
    for kind, content in re.findall(r"^(CLIENT|ASSISTANT|CALL|RESULT):[ ]?(.*?)(?=^(?:CLIENT|ASSISTANT|CALL|RESULT):|\Z)", body, re.S | re.M):
        content = content.strip()
        if kind == "CLIENT": messages.append({"role": "user", "content": content})
        elif kind == "RESULT": messages.append({"role": "tool", "content": content})
        elif kind == "ASSISTANT": messages.append({"role": "assistant", "content": content})
        else:
            name, _, args = content.partition(" "); call = {"function": {"name": name, "arguments": json.loads(args)}}
            # words followed by a CALL belong to the same turn
            if messages and messages[-1]["role"] == "assistant": messages[-1].setdefault("tool_calls", []).append(call)
            else: messages.append({"role": "assistant", "content": "", "tool_calls": [call]})
    return messages
