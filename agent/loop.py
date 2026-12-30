import json
from agent import llm, tools

NEEDS_APPROVAL = {
    "submit_leave_request",
    "decide_leave_request",
    "cancel_leave_request",
}


def run_tool(call, approve):
    fn_info = call.get("function", {})
    name = fn_info.get("name", "")
    if name in NEEDS_APPROVAL:
        raw_args = fn_info.get("arguments") or "{}"
        try:
            args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
        except Exception:
            args = {}
        if not approve(name, args):
            return json.dumps(
                {"error": "کاربر انجام این عملیات را تایید نکرد."},
                ensure_ascii=False,
            )
    return tools.execute(call)


def run_turn(messages, user_text, approve, max_steps=6):
    messages.append({"role": "user", "content": user_text})
    for _ in range(max_steps):
        reply = llm.chat(messages, tools.TOOLS)
        messages.append(reply)
        if not reply.get("tool_calls"):
            return reply["content"]
        for call in reply["tool_calls"]:
            result = run_tool(call, approve)
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call["id"],
                    "content": result,
                }
            )
    return "(متوقف شد: حداکثر ۶ مرحله فراخوانی ابزار انجام شد)"
