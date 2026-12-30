import sys
import arabic_reshaper
from bidi.algorithm import get_display
from agent import accounts, conversation, loop


def fa(text: str) -> str:
    """تبدیل متن فارسی به فرمت قابل نمایش در ترمینال ویندوز"""
    if not text:
        return text
    lines = str(text).split("\n")
    return "\n".join(get_display(arabic_reshaper.reshape(line)) for line in lines)


def ask_user_approval(tool_name, args):
    print(fa(f"\n⚠️  تایید انسان لازم است برای اجرای [{tool_name}]:"))
    print(fa(f"    پارامترها: {args}"))
    ans = input(fa("    آیا تایید می‌کنید؟ [y/N]: ")).strip().lower()
    return ans in ("y", "yes", "بله")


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


def main():
    if "--simple" in sys.argv:
        messages = conversation.new_conversation()
        print(fa("حالت ساده (بدون ابزار). برای خروج /exit و برای پاک کردن حافظه /forget را بزنید."))
        while True:
            text = input(fa("\nشما: ")).strip()
            if not text:
                continue
            if text == "/exit":
                break
            if text == "/forget":
                messages = conversation.new_conversation()
                print(fa("گفتگو پاک شد."))
                continue
            print(fa(f"دستیار: {conversation.chat_once(messages, text)}"))
        return

    messages = conversation.new_conversation(build_system_prompt())
    user = accounts.get_current_user()
    print(fa("=== دستیار مرخصی کارخانه صنعتی نمونه ==="))
    print(fa(f"کاربر فعلی: {user['full_name']} (کد: {user['emp_id']} | {user['department']})"))
    print(fa("دستورات: /switch <کد_پرسنلی>  |  /who  |  /forget  |  /exit\n"))

    while True:
        text = input(fa("شما: ")).strip()
        if not text:
            continue
        if text == "/exit":
            break
        if text == "/who":
            u = accounts.get_current_user()
            print(fa(f"کاربر فعلی: {u['full_name']} (کد: {u['emp_id']} | {u['department']} | {u['role']})"))
            continue
        if text == "/forget":
            messages = conversation.new_conversation(build_system_prompt())
            print(fa("تاریخچه گفتگو پاک شد."))
            continue
        if text.startswith("/switch"):
            parts = text.split()
            if len(parts) != 2 or not parts[1].isdigit():
                print(fa("فرمت صحیح: /switch 1043"))
                continue
            try:
                u = accounts.set_current_emp_id(int(parts[1]))
                messages = conversation.new_conversation(build_system_prompt())
                print(fa(f"کاربر تغییر کرد به: {u['full_name']} (کد: {u['emp_id']} | {u['department']})"))
            except ValueError as err:
                print(fa(f"خطا: {err}"))
            continue

        reply = loop.run_turn(messages, text, ask_user_approval)
        print(fa(f"\nدستیار: {reply}\n"))


if __name__ == "__main__":
    main()