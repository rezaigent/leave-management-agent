import json
from datetime import datetime
from agent.accounts import read_data, write_data


def _jalali_to_days(date_str):
    """تبدیل تاریخ شمسی YYYY-MM-DD به تعداد روز ترتیبی برای محاسبه دقیق فاصله و توالی."""
    parts = date_str.strip().split("-")
    if len(parts) != 3:
        raise ValueError(f"فرمت تاریخ نامعتبر است: {date_str} (فرمت صحیح: YYYY-MM-DD)")
    y, m, d = int(parts[0]), int(parts[1]), int(parts[2])
    if not (1 <= m <= 12 and 1 <= d <= 31):
        raise ValueError(f"تاریخ نامعتبر است: {date_str}")
    if m <= 6:
        days_in_month = 31
    elif m <= 11:
        days_in_month = 30
    else:
        days_in_month = 30 if (y % 4 == 3) else 29
    if d > days_in_month:
        raise ValueError(f"روز {d} برای ماه {m} معتبر نیست: {date_str}")

    month_starts = [0, 0, 31, 62, 93, 124, 155, 186, 216, 246, 276, 306, 336]
    return y * 365 + (y // 4) + month_starts[m] + d


def _date_range_list(start_date, end_date):
    s = _jalali_to_days(start_date)
    e = _jalali_to_days(end_date)
    if e < s:
        raise ValueError("تاریخ پایان نمی‌تواند قبل از تاریخ شروع باشد.")
    # تولید رشته‌های تاریخ در بازه (برای بررسی تعطیلات)
    y, m, d = map(int, start_date.split("-"))
    dates = []
    for _ in range(e - s + 1):
        dates.append(f"{y:04d}-{m:02d}-{d:02d}")
        d += 1
        max_d = 31 if m <= 6 else (30 if m <= 11 else (30 if y % 4 == 3 else 29))
        if d > max_d:
            d = 1
            m += 1
            if m > 12:
                m = 1
                y += 1
    return dates


def _dates_overlap(s1, e1, s2, e2):
    return not (e1 < s2 or e2 < s1)


def _calculate_workdays(start_date, end_date, holidays):
    all_dates = _date_range_list(start_date, end_date)
    holiday_set = set(holidays or [])
    workdays = [dt for dt in all_dates if dt not in holiday_set]
    return len(workdays)


# --- توابع ابزارها (Tools) ---


def get_my_leave_info(emp_id):
    employees = read_data("employees.json")
    emp = employees.get(str(emp_id))
    if not emp:
        return {"error": f"کارمند با کد پرسنلی {emp_id} یافت نشد."}

    mgr = employees.get(str(emp["manager_id"])) if emp.get("manager_id") else None
    requests = read_data("leave_requests.json")
    my_reqs = [r for r in requests if r["emp_id"] == int(emp_id)]

    return {
        "emp_id": emp["emp_id"],
        "full_name": emp["full_name"],
        "department": emp["department"],
        "role": emp["role"],
        "employment_status": emp["employment_status"],
        "leave_balance_days": emp["leave_balance_days"],
        "manager": (
            {"emp_id": mgr["emp_id"], "full_name": mgr["full_name"]} if mgr else None
        ),
        "requests": my_reqs[-10:],
    }


def find_employee(name, department=None):
    employees = read_data("employees.json")
    query = name.strip()
    matches = []
    for emp in employees.values():
        if query in emp["full_name"]:
            if department and department.strip() not in emp["department"]:
                continue
            matches.append(
                {
                    "emp_id": emp["emp_id"],
                    "full_name": emp["full_name"],
                    "department": emp["department"],
                    "role": emp["role"],
                    "employment_status": emp["employment_status"],
                }
            )
    return {
        "total_matches": len(matches),
        "employees": matches[:5],
        "truncated": len(matches) > 5,
    }


def get_policies():
    return read_data("policies.json")


def check_availability(emp_id, substitute_id, start_date, end_date):
    employees = read_data("employees.json")
    policies = read_data("policies.json")
    requests = read_data("leave_requests.json")

    emp = employees.get(str(emp_id))
    sub = employees.get(str(substitute_id))
    if not emp:
        return {"error": f"کارمند {emp_id} یافت نشد."}
    if not sub:
        return {"error": f"جانشین با کد {substitute_id} یافت نشد."}
    if int(emp_id) == int(substitute_id):
        return {"available": False, "reason": "کارمند نمی‌تواند جانشین خودش باشد."}
    if sub["employment_status"] != "active":
        return {"available": False, "reason": f"وضعیت شغلی {sub['full_name']} غیرفعال است."}

    workdays = _calculate_workdays(start_date, end_date, policies.get("holidays", []))
    active_statuses = {"approved", "pending_manager", "pending_substitute"}

    for r in requests:
        if r["overall_status"] not in active_statuses:
            continue
        if not _dates_overlap(start_date, end_date, r["start_date"], r["end_date"]):
            continue
        if r["emp_id"] == int(emp_id):
            return {
                "available": False,
                "reason": f"شما قبلاً برای این بازه درخواست فعال ({r['request_id']} - {r['overall_status']}) دارید.",
            }
        if r["emp_id"] == int(substitute_id):
            return {
                "available": False,
                "reason": f"{sub['full_name']} در این بازه خودش درخواست مرخصی ({r['request_id']} - {r['overall_status']}) دارد.",
            }
        if not policies.get("allow_concurrent_substitute", False) and r.get("substitute_id") == int(substitute_id):
            return {
                "available": False,
                "reason": f"{sub['full_name']} در این بازه قبلاً به عنوان جانشین همکار دیگری ({r['request_id']}) ثبت شده است.",
            }

    # بررسی وضعیت مدیر مستقیم برای ارجاع خودکار
    mgr_id = emp.get("manager_id")
    effective_mgr_id = mgr_id
    escalated_from = None
    if mgr_id and policies.get("escalate_to_skip_level_manager_if_on_leave", True):
        for r in requests:
            if r["emp_id"] == mgr_id and r["overall_status"] == "approved":
                if _dates_overlap(start_date, end_date, r["start_date"], r["end_date"]):
                    mgr_obj = employees.get(str(mgr_id))
                    if mgr_obj and mgr_obj.get("manager_id"):
                        escalated_from = mgr_id
                        effective_mgr_id = mgr_obj["manager_id"]
                    break

    effective_mgr = employees.get(str(effective_mgr_id)) if effective_mgr_id else None
    return {
        "available": True,
        "requested_workdays": workdays,
        "employee_balance": emp["leave_balance_days"],
        "sufficient_balance": emp["leave_balance_days"] >= workdays,
        "approving_manager": (
            {"emp_id": effective_mgr["emp_id"], "full_name": effective_mgr["full_name"]}
            if effective_mgr
            else None
        ),
        "escalated_from_manager_id": escalated_from,
    }


def submit_leave_request(emp_id, start_date, end_date, substitute_id, reason="مرخصی"):
    employees = read_data("employees.json")
    policies = read_data("policies.json")
    requests = read_data("leave_requests.json")

    emp = employees.get(str(emp_id))
    if not emp:
        return {"error": f"کارمند {emp_id} یافت نشد."}
    if emp["employment_status"] != "active":
        return {"error": "کارمند غیرفعال مجاز به ثبت مرخصی نیست."}

    workdays = _calculate_workdays(start_date, end_date, policies.get("holidays", []))
    if workdays <= 0:
        return {"error": "بازه انتخابی شامل هیچ روز کاری نیست (تمام روزها تعطیل رسمی است)."}
    if workdays > policies.get("max_consecutive_days", 10):
        return {
            "error": f"تعداد روز درخواستی ({workdays}) از سقف مجاز ({policies.get('max_consecutive_days', 10)} روز متوالی) بیشتر است."
        }
    if not policies.get("allow_negative_balance", False) and emp["leave_balance_days"] < workdays:
        return {
            "error": f"مانده مرخصی کافی نیست. مانده فعلی: {emp['leave_balance_days']} روز، درخواستی: {workdays} روز."
        }

    active_statuses = {"approved", "pending_manager", "pending_substitute"}
    for r in requests:
        if r["emp_id"] == int(emp_id) and r["overall_status"] in active_statuses:
            if _dates_overlap(start_date, end_date, r["start_date"], r["end_date"]):
                return {"error": f"شما قبلاً برای این بازه درخواست فعال ({r['request_id']}) دارید."}

    avail = check_availability(emp_id, substitute_id, start_date, end_date)
    if not avail.get("available"):
        return {"error": avail.get("reason") or avail.get("error")}

    approving_mgr = avail.get("approving_manager")
    new_num = len(requests) + 1
    req_id = f"REQ-2026-{new_num:03d}"
    new_req = {
        "request_id": req_id,
        "emp_id": int(emp_id),
        "start_date": start_date,
        "end_date": end_date,
        "requested_days": workdays,
        "reason": reason,
        "substitute_id": int(substitute_id),
        "manager_id": approving_mgr["emp_id"] if approving_mgr else None,
        "escalated_from_manager_id": avail.get("escalated_from_manager_id"),
        "substitute_approval": {"status": "pending", "decided_at": None, "comment": None},
        "manager_approval": {"status": "pending", "decided_at": None, "comment": None},
        "overall_status": "pending_substitute",
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
    requests.append(new_req)
    write_data("leave_requests.json", requests)

    return {
        "status": "submitted",
        "request": new_req,
        "note": (
            f"به دلیل مرخصی مدیر مستقیم، درخواست به مدیر بالاسری ({approving_mgr['full_name']}) ارجاع شد."
            if avail.get("escalated_from_manager_id")
            else "درخواست ثبت شد و منتظر تایید جانشین است."
        ),
    }


def get_pending_approvals(emp_id):
    employees = read_data("employees.json")
    requests = read_data("leave_requests.json")
    uid = int(emp_id)

    as_substitute = []
    as_manager = []
    for r in requests:
        requester = employees.get(str(r["emp_id"]), {})
        summary = {
            "request_id": r["request_id"],
            "emp_id": r["emp_id"],
            "requester_name": requester.get("full_name", "نامشخص"),
            "department": requester.get("department", ""),
            "start_date": r["start_date"],
            "end_date": r["end_date"],
            "requested_days": r["requested_days"],
            "reason": r.get("reason", ""),
            "overall_status": r["overall_status"],
        }
        if r["overall_status"] == "pending_substitute" and r.get("substitute_id") == uid:
            as_substitute.append(summary)
        elif r["overall_status"] == "pending_manager" and r.get("manager_id") == uid:
            as_manager.append(summary)

    return {
        "pending_as_substitute": as_substitute,
        "pending_as_manager": as_manager,
    }


def decide_leave_request(request_id, approver_id, decision, comment=""):
    if decision not in ("approved", "rejected"):
        return {"error": "مقدار decision فقط باید 'approved' یا 'rejected' باشد."}

    employees = read_data("employees.json")
    requests = read_data("leave_requests.json")
    uid = int(approver_id)
    now = datetime.now().isoformat(timespec="seconds")

    target = next((r for r in requests if r["request_id"] == request_id), None)
    if not target:
        return {"error": f"درخواست {request_id} یافت نشد."}

    if target["overall_status"] == "pending_substitute":
        if target.get("substitute_id") != uid:
            return {"error": "شما جانشین تعیین‌شده این درخواست نیستید و مجاز به تایید/رد آن نیستید."}
        target["substitute_approval"] = {"status": decision, "decided_at": now, "comment": comment}
        target["overall_status"] = "pending_manager" if decision == "approved" else "rejected_by_substitute"

    elif target["overall_status"] == "pending_manager":
        if target.get("manager_id") != uid:
            return {"error": "شما مدیر تاییدکننده این درخواست نیستید و مجاز به تایید/رد آن نیستید."}
        target["manager_approval"] = {"status": decision, "decided_at": now, "comment": comment}
        if decision == "approved":
            emp = employees.get(str(target["emp_id"]))
            if emp["leave_balance_days"] < target["requested_days"]:
                return {"error": "مانده مرخصی کارمند در حال حاضر کافی نیست."}
            emp["leave_balance_days"] -= target["requested_days"]
            target["overall_status"] = "approved"
            write_data("employees.json", employees)
        else:
            target["overall_status"] = "rejected_by_manager"
    else:
        return {"error": f"این درخواست در وضعیت '{target['overall_status']}' است و قابل تصمیم‌گیری نیست."}

    write_data("leave_requests.json", requests)
    return {"status": "updated", "request_id": request_id, "new_overall_status": target["overall_status"]}


def cancel_leave_request(request_id, emp_id):
    employees = read_data("employees.json")
    requests = read_data("leave_requests.json")
    policies = read_data("policies.json")
    ref_date = policies.get("current_reference_date", "1405-10-03")

    target = next((r for r in requests if r["request_id"] == request_id), None)
    if not target:
        return {"error": f"درخواست {request_id} یافت نشد."}
    if target["emp_id"] != int(emp_id):
        return {"error": "فقط خود درخواست‌دهنده مجاز به لغو درخواست است."}
    if target["overall_status"] not in ("pending_substitute", "pending_manager", "approved"):
        return {"error": f"درخواست در وضعیت '{target['overall_status']}' قابل لغو نیست."}
    if target["start_date"] <= ref_date:
        return {"error": "درخواست‌هایی که تاریخ شروع آن‌ها گذشته یا امروز است قابل لغو نیستند."}

    if target["overall_status"] == "approved":
        emp = employees.get(str(emp_id))
        emp["leave_balance_days"] += target["requested_days"]
        write_data("employees.json", employees)

    target["overall_status"] = "cancelled"
    write_data("leave_requests.json", requests)
    return {"status": "cancelled", "request_id": request_id}


# --- اسکیماهای JSON برای مدل (OpenAI Tool Schemas) ---

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_my_leave_info",
            "description": "دریافت مانده مرخصی، نام مدیر مستقیم و لیست آخرین درخواست‌های مرخصی یک کارمند.",
            "parameters": {
                "type": "object",
                "properties": {
                    "emp_id": {"type": "integer", "description": "کد پرسنلی عددی کارمند"}
                },
                "required": ["emp_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "find_employee",
            "description": "جستجوی کارمند بر اساس نام یا نام خانوادگی و دپارتمان اختیاری (حداکثر ۵ نتیجه برمی‌گرداند).",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "نام یا بخشی از نام و نام خانوادگی"},
                    "department": {"type": "string", "description": "نام دپارتمان در صورت نیاز (مثلاً آی تی، تولید، فروش)"},
                },
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_policies",
            "description": "دریافت قوانین مرخصی کارخانه، تاریخ مرجع فعلی و لیست تعطیلات رسمی.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_availability",
            "description": "بررسی آزاد بودن جانشین، محاسبه روزهای کاری با کسر تعطیلات، و بررسی وضعیت مرخصی مدیر برای ارجاع.",
            "parameters": {
                "type": "object",
                "properties": {
                    "emp_id": {"type": "integer", "description": "کد پرسنلی درخواست‌دهنده"},
                    "substitute_id": {"type": "integer", "description": "کد پرسنلی جانشین"},
                    "start_date": {"type": "string", "description": "تاریخ شروع به فرمت YYYY-MM-DD"},
                    "end_date": {"type": "string", "description": "تاریخ پایان به فرمت YYYY-MM-DD"},
                },
                "required": ["emp_id", "substitute_id", "start_date", "end_date"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "submit_leave_request",
            "description": "ثبت نهایی درخواست مرخصی در سیستم پس از بررسی قوانین.",
            "parameters": {
                "type": "object",
                "properties": {
                    "emp_id": {"type": "integer", "description": "کد پرسنلی درخواست‌دهنده"},
                    "start_date": {"type": "string", "description": "تاریخ شروع YYYY-MM-DD"},
                    "end_date": {"type": "string", "description": "تاریخ پایان YYYY-MM-DD"},
                    "substitute_id": {"type": "integer", "description": "کد پرسنلی جانشین"},
                    "reason": {"type": "string", "description": "علت مرخصی"},
                },
                "required": ["emp_id", "start_date", "end_date", "substitute_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_pending_approvals",
            "description": "مشاهده کارتابل درخواست‌های منتظر تایید کاربر به عنوان جانشین یا مدیر.",
            "parameters": {
                "type": "object",
                "properties": {
                    "emp_id": {"type": "integer", "description": "کد پرسنلی کاربر تاییدکننده"}
                },
                "required": ["emp_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "decide_leave_request",
            "description": "تایید یا رد یک درخواست مرخصی توسط جانشین یا مدیر.",
            "parameters": {
                "type": "object",
                "properties": {
                    "request_id": {"type": "string", "description": "شناسه درخواست مثل REQ-2026-006"},
                    "approver_id": {"type": "integer", "description": "کد پرسنلی فرد تصمیم‌گیرنده"},
                    "decision": {"type": "string", "enum": ["approved", "rejected"], "description": "تایید یا رد"},
                    "comment": {"type": "string", "description": "توضیح یا دلیل تصمیم"},
                },
                "required": ["request_id", "approver_id", "decision"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "cancel_leave_request",
            "description": "لغو درخواست مرخصی توسط خود کارمند پیش از تاریخ شروع.",
            "parameters": {
                "type": "object",
                "properties": {
                    "request_id": {"type": "string", "description": "شناسه درخواست"},
                    "emp_id": {"type": "integer", "description": "کد پرسنلی درخواست‌دهنده"},
                },
                "required": ["request_id", "emp_id"],
            },
        },
    },
]

# جدول نگاشت ابزارها (Dispatch Table)
FUNCTIONS = {
    "get_my_leave_info": get_my_leave_info,
    "find_employee": find_employee,
    "get_policies": get_policies,
    "check_availability": check_availability,
    "submit_leave_request": submit_leave_request,
    "get_pending_approvals": get_pending_approvals,
    "decide_leave_request": decide_leave_request,
    "cancel_leave_request": cancel_leave_request,
}


def execute(call):
    fn_info = call.get("function", {})
    name = fn_info.get("name", "")
    fn = FUNCTIONS.get(name)
    if not fn:
        return json.dumps({"error": f"ابزار ناشناخته: {name}"}, ensure_ascii=False)

    raw_args = fn_info.get("arguments") or "{}"
    try:
        args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
        result = fn(**args)
        return json.dumps(result, ensure_ascii=False)
    except Exception as exc:
        return json.dumps({"error": str(exc)}, ensure_ascii=False)
