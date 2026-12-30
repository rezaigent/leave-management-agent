import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from agent import accounts, tools, loop, llm


def run_tests():
    # 1. Test get_my_leave_info
    info = tools.get_my_leave_info(1042)
    assert info["emp_id"] == 1042
    assert info["leave_balance_days"] == 12
    assert info["manager"]["emp_id"] == 1008

    # 2. Test find_employee (3 Ali Mohammadi)
    res = tools.find_employee("علی محمدی")
    assert res["total_matches"] == 3
    assert len(res["employees"]) == 3

    # 3. Test check_availability (conflict with Reza 1044)
    c1 = tools.check_availability(1042, 1044, "1405-10-15", "1405-10-17")
    assert c1["available"] is False

    # 4. Test check_availability (concurrent substitute Pouya 1045)
    c2 = tools.check_availability(1042, 1045, "1405-10-20", "1405-10-21")
    assert c2["available"] is False

    # 5. Test skip-level escalation (Nima 1060, supervisor 1010 is on leave 1405-10-25..27 -> escalates to 1009)
    c3 = tools.check_availability(1060, 1062, "1405-10-25", "1405-10-26")
    assert c3["available"] is True
    assert c3["escalated_from_manager_id"] == 1010
    assert c3["approving_manager"]["emp_id"] == 1009

    # 6. Test holiday exclusion (1405-10-22 is holiday -> 1405-10-21..23 is 2 workdays)
    c4 = tools.check_availability(1042, 1043, "1405-10-21", "1405-10-23")
    assert c4["available"] is True
    assert c4["requested_workdays"] == 2

    # 7. Test execute() error handling (never crashes)
    err1 = json.loads(tools.execute({"function": {"name": "unknown_tool", "arguments": "{}"}}))
    assert "error" in err1

    err2 = json.loads(tools.execute({"function": {"name": "get_my_leave_info", "arguments": "bad_json"}}))
    assert "error" in err2

    # 8. Test NEEDS_APPROVAL denial in loop.run_tool
    denied = json.loads(
        loop.run_tool(
            {"function": {"name": "submit_leave_request", "arguments": "{}"}},
            approve=lambda name, args: False,
        )
    )
    assert "error" in denied

    # 9. Test run_turn with mocked llm.chat
    orig_chat = llm.chat
    calls = iter([
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "get_my_leave_info", "arguments": '{"emp_id": 1042}'},
                }
            ],
        },
        {"role": "assistant", "content": "مانده مرخصی شما ۱۲ روز است."},
    ])
    llm.chat = lambda msgs, tls=None, model=None: next(calls)
    try:
        msgs = [{"role": "system", "content": "test"}]
        ans = loop.run_turn(msgs, "چقدر مرخصی دارم؟", approve=lambda n, a: True)
        assert "۱۲" in ans
    finally:
        llm.chat = orig_chat

    print("All smoke tests passed!")


if __name__ == "__main__":
    run_tests()
