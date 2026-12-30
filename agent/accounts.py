import json
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

# کاربر پیش‌فرض لاگین‌شده (سارا رضایی - کارمند واحد آی تی)
_CURRENT_EMP_ID = 1042


def read_data(filename):
    path = DATA_DIR / filename
    return json.loads(path.read_text(encoding="utf-8"))


def write_data(filename, data):
    path = DATA_DIR / filename
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def get_current_emp_id():
    return _CURRENT_EMP_ID


def set_current_emp_id(emp_id):
    global _CURRENT_EMP_ID
    employees = read_data("employees.json")
    key = str(emp_id)
    if key not in employees:
        raise ValueError(f"کد پرسنلی {emp_id} در سیستم یافت نشد.")
    _CURRENT_EMP_ID = int(emp_id)
    return employees[key]


def get_current_user():
    employees = read_data("employees.json")
    return employees.get(str(_CURRENT_EMP_ID))
