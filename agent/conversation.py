from pathlib import Path
from agent import llm


def load_system_prompt(path="prompts/system.txt"):
    return Path(path).read_text(encoding="utf-8").strip()


def new_conversation(system_prompt=None):
    prompt = system_prompt if system_prompt is not None else load_system_prompt()
    return [{"role": "system", "content": prompt}]


def chat_once(messages, user_text):
    messages.append({"role": "user", "content": user_text})
    reply = llm.chat(messages)
    messages.append(reply)
    return reply["content"]
