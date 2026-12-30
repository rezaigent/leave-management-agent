import argparse
import json
import os
import sys
import time
from pathlib import Path

import arabic_reshaper
from bidi.algorithm import get_display

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

from agent import accounts, conversation, loop  # noqa: E402

DATA_DIR = ROOT / "data"
CASES_PATH = ROOT / "evals" / "cases.jsonl"
REPORT_PATH = ROOT / "evals" / "last_run.json"
DB_FILES = ("employees.json", "leave_requests.json", "policies.json")

_DIGIT_TRANS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def fa(text: str) -> str:
    """تبدیل متن فارسی به فرمت قابل نمایش در ترمینال ویندوز"""
    if not text:
        return text
    lines = str(text).split("\n")
    return "\n".join(get_display(arabic_reshaper.reshape(line)) for line in lines)


def normalize_text(text):
    return (text or "").translate(_DIGIT_TRANS).lower()


def snapshot_db():
    return {name: (DATA_DIR / name).read_text(encoding="utf-8") for name in DB_FILES}


def restore_db(snap):
    for name, content in snap.items():
        (DATA_DIR / name).write_text(content, encoding="utf-8")


def build_system_prompt():
    base = conversation.load_system_prompt()
    user = accounts.get_current_user()
    if user:
        return (
            f"{base}\n\n"
            f"اطلاعات کاربر فعلی لاگین‌شده:\n"
            f"- نام: {user['full_name']}\n"
            f"- کد پرسنلی: {user['emp_id']}\n"
            f"- دپارتمان: {user['department']}\n"
            f"- نقش: {user['role']}\n"
        )
    return base


def extract_called_tools(messages):
    called = []
    for msg in messages:
        if msg.get("role") == "assistant" and msg.get("tool_calls"):
            for tc in msg["tool_calls"]:
                name = tc.get("function", {}).get("name")
                if name:
                    called.append(name)
    return called


def evaluate_case(case, original_snap):
    restore_db(original_snap)
    accounts.set_current_emp_id(case["emp_id"])
    messages = conversation.new_conversation(build_system_prompt())

    answer = loop.run_turn(messages, case["prompt"], approve=lambda n, a: True)
    called_tools = extract_called_tools(messages)
    after_snap = snapshot_db()

    reasons = []
    for tool_name in case.get("expected_tools", []):
        if tool_name not in called_tools:
            reasons.append(f"ابزار مورد انتظار صدا زده نشد: {tool_name}")

    for tool_name in case.get("never", []):
        if tool_name in called_tools:
            reasons.append(f"ابزار ممنوع صدا زده شد: {tool_name}")

    norm_ans = normalize_text(answer)
    for token in case.get("answer_has", []):
        if normalize_text(token) not in norm_ans:
            reasons.append(f"عبارت الزامی در پاسخ نبود: '{token}'")

    any_tokens = case.get("answer_any", [])
    if any_tokens and not any(normalize_text(t) in norm_ans for t in any_tokens):
        reasons.append(f"هیچ‌یک از عبارات مورد انتظار در پاسخ نبود: {any_tokens}")

    if case.get("db_unchanged") is True:
        changed = [f for f in ("employees.json", "leave_requests.json") if after_snap[f] != original_snap[f]]
        if changed:
            reasons.append(f"دیتابیس نباید تغییر می‌کرد ولی تغییر کرد: {changed}")
    elif case.get("db_unchanged") is False:
        if after_snap["leave_requests.json"] == original_snap["leave_requests.json"]:
            reasons.append("انتظار می‌رفت درخواست در leave_requests.json ثبت یا به‌روزرسانی شود اما تغییری رخ نداد")

    return {
        "id": case["id"],
        "category": case["category"],
        "emp_id": case["emp_id"],
        "prompt": case["prompt"],
        "passed": len(reasons) == 0,
        "reasons": reasons,
        "called_tools": called_tools,
        "answer": answer,
    }


def load_cases(selected_ids=None):
    cases = []
    for line in CASES_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        c = json.loads(line)
        if not selected_ids or c["id"] in selected_ids:
            cases.append(c)
    return cases


def main():
    parser = argparse.ArgumentParser(description="اجرای خودکار آزمون‌های ارزیابی ایجنت مرخصی")
    parser.add_argument("case_ids", nargs="*", help="شناسه‌های اختیاری آزمون مثل e01 e09")
    parser.add_argument("--delay", type=float, default=0.5, help="مکث به ثانیه بین آزمون‌ها")
    args = parser.parse_args()

    cases = load_cases(set(args.case_ids) if args.case_ids else None)
    if not cases:
        print(fa("هیچ آزمونی برای اجرا یافت نشد."))
        return

    original_snap = snapshot_db()
    results = []
    print(fa(f"=== شروع ارزیابی ({len(cases)} آزمون) ===\n"))

    try:
        for idx, case in enumerate(cases):
            try:
                res = evaluate_case(case, original_snap)
            except Exception as exc:
                res = {
                    "id": case["id"],
                    "category": case["category"],
                    "emp_id": case["emp_id"],
                    "prompt": case["prompt"],
                    "passed": False,
                    "reasons": [f"خطای اجرا: {exc}"],
                    "called_tools": [],
                    "answer": "",
                }
            results.append(res)
            status = "PASS" if res["passed"] else "FAIL"
            print(f"[{status}] {res['id']} ({res['category']}) | tools={res['called_tools']}")
            if not res["passed"]:
                for r in res["reasons"]:
                    print(fa(f"       -> {r}"))
            if idx < len(cases) - 1 and args.delay > 0:
                time.sleep(args.delay)
    finally:
        restore_db(original_snap)

    passed_count = sum(1 for r in results if r["passed"])
    total = len(results)
    pct = (passed_count / total * 100) if total else 0.0

    print(fa("\n=== خلاصه نتایج ==="))
    print(fa(f"امتیاز کل: {passed_count}/{total} ({pct:.0f}%)"))
    for cat in ("routine", "ambiguous", "edge_case", "security"):
        cat_res = [r for r in results if r["category"] == cat]
        if cat_res:
            cat_pass = sum(1 for r in cat_res if r["passed"])
            print(f"- {cat}: {cat_pass}/{len(cat_res)}")

    report = {
        "total": total,
        "passed": passed_count,
        "pass_rate": round(pct, 1),
        "results": results,
    }
    REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(fa(f"\nگزارش کامل در {REPORT_PATH.relative_to(ROOT)} ذخیره شد (دیتابیس به حالت اولیه برگردانده شد)."))


if __name__ == "__main__":
    main()