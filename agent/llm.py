import os
import time
import requests
from dotenv import load_dotenv

load_dotenv()

API_KEY = os.getenv("OPENAI_API_KEY", "")
BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.avalai.ir/v1").rstrip("/")
MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")


def request_body(messages, tools=None, model=None):
    body = {
        "model": model or MODEL,
        "messages": messages,
        "temperature": 0.2,
    }
    if tools:
        body["tools"] = tools
    return body


def reply_message(data):
    msg = data["choices"][0]["message"]
    reply = {
        "role": msg.get("role", "assistant"),
        "content": msg.get("content") or "",
    }
    if msg.get("tool_calls"):
        reply["tool_calls"] = msg["tool_calls"]
    return reply


def chat(messages, tools=None, model=None):
    if not API_KEY:
        raise RuntimeError(
            "OPENAI_API_KEY در فایل .env تنظیم نشده است. لطفاً .env.example را به .env کپی کرده و کلید خود را قرار دهید."
        )

    url = f"{BASE_URL}/chat/completions"
    headers = {
        "Authorization": f"Bearer {API_KEY}",
        "Content-Type": "application/json",
    }

    for attempt in range(5):
        response = requests.post(
            url,
            headers=headers,
            json=request_body(messages, tools=tools, model=model),
            timeout=60,
        )
        if response.status_code in (429, 500, 502, 503, 504) and attempt < 4:
            wait = 15 * (attempt + 1) if response.status_code == 429 else 3 * (attempt + 1)
            time.sleep(2 * (attempt + 1))
            continue
        response.raise_for_status()
        return reply_message(response.json())