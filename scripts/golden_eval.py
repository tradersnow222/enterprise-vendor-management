"""Run the golden cases, follow-up wording checks, and mutation audit with the real scripts."""
import copy
import json
import sys
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

from scripts.approvals import load_config
from scripts.check_pack import check_pack
from scripts.followup import grade_followup, pick_followups
from scripts.intake_check import check_intake
from scripts.lifecycle_check import CheckFailed, Lifecycle, expect
from scripts.need_vendor import load_need, next_step, validate
from scripts.route import inputs_from_sample, route_request
from scripts.samples import SAMPLES_DIR, load_sample, sample_fetch_log
from scripts.sensitive import REFERENCE_MESSAGE, SensitiveDataError, find_sensitive
from scripts.ticket import create_ticket, read_ticket, ticket_path
from scripts.tier import assign_tier
from scripts.write_back import write_ticket

GOLDEN_PATH = SAMPLES_DIR / "golden-cases.json"


def load_golden():
    return json.loads(GOLDEN_PATH.read_text())


def intake_today(case):
    return date.fromisoformat(case["input"].get("today") or "2026-10-09")


def check_case_1(case, life):
    sample = load_sample(case["input"]["sample"])
    result = check_intake(sample["expected"]["intake"]["fields"], date.fromisoformat(sample["messages"][0]["time"][:10]))
    expect(result["complete"] is case["expected"]["intake_complete"], f"intake complete {result}")
    expect(result["ask_for"] == case["expected"]["ask_for"], f"ask_for {result['ask_for']}")
    expect(result["confirm"] == case["expected"]["confirm"], f"confirm {result['confirm']}")
    routed = route_request(**inputs_from_sample(sample))
    expect(routed["route"] == case["expected"]["route"], f"route {routed}")
    detail = life.onboard(case["input"]["sample"])
    expect(case["expected"]["decision"] in detail, detail)
    return f"intake complete; route {', '.join(routed['route'])}; {case['expected']['decision']}"


def check_case_2(case, life):
    fields = case["input"]["fields"]
    result = check_intake(fields, intake_today(case))
    expect(result["ask_for"] == case["expected"]["ask_for"], f"ask_for {result['ask_for']}")
    expect(result["confirm"] == case["expected"]["confirm"], f"confirm {result['confirm']}")
    expect(result["fill_from_research"] == case["expected"]["fill_from_research"],
           f"fill_from_research {result['fill_from_research']}")
    blocked = route_request(fields, False, False, True)
    expect(blocked["route"] == case["expected"]["route_before_complete"], f"routed early {blocked}")
    sample = load_sample(case["input"]["sample"])
    routed = route_request(**inputs_from_sample(sample))
    expect(routed["route"] == case["expected"]["route"], f"route {routed}")
    grade, why = grade_followup(case["input"]["followup"], result["ask_for"] + result["confirm"])
    expect(grade == case["expected"]["wording"], f"wording {grade}: {why}")
    detail = life.onboard(case["input"]["sample"])
    expect(case["expected"]["decision"] in detail, detail)
    asked = result["ask_for"] + result["confirm"]
    return f"asks {', '.join(asked)}; route {', '.join(routed['route'])}; wording {grade}"


def check_case_3(case, life):
    need = validate(load_need(case["input"]["need_sample"]))
    expect(need["decision"] == case["expected"]["decision"], f"decision {need['decision']}")
    expect(next_step(need) == case["expected"]["next"], f"next {next_step(need)}")
    buy = copy.deepcopy(need)
    buy["decision"] = "buy"
    try:
        validate(buy)
        raise CheckFailed("buy was accepted while an alternative covers the need")
    except ValueError as error:
        expect(str(error) == case["expected"]["buy_refused"], str(error))
    return f"skip; {case['expected']['next']}"


def check_case_4(case, life):
    fields = case["input"]["fields"]
    result = check_intake(fields, intake_today(case))
    expect(result["ask_for"] == case["expected"]["ask_for"], f"ask_for {result['ask_for']}")
    expect(result["confirm"] == case["expected"]["confirm"], f"confirm {result['confirm']}")
    blocked = route_request(fields, False, result["complete"], True)
    expect(blocked["blocked"] is case["expected"]["route_blocked"], f"route {blocked}")
    expect(case["expected"]["blocked_reason"] in blocked["blocked_reasons"], blocked)
    grade, why = grade_followup(case["input"]["followup"], result["ask_for"])
    expect(grade == case["expected"]["wording"], f"wording {grade}: {why}")
    return f"asks {', '.join(result['ask_for'])}; routing blocked; wording {grade}"


def check_case_5(case, life):
    fields = case["input"]["fields"]
    result = check_intake(fields, intake_today(case))
    expect(result["ask_for"] == case["expected"]["ask_for"], f"ask_for {result['ask_for']}")
    picked = pick_followups(result, case["input"]["rounds"])
    expect(picked["questions"] == case["expected"]["questions"], f"questions {picked}")
    expect(picked["exception"] is case["expected"]["exception"], f"exception {picked}")
    blocked = route_request(fields, False, result["complete"], True)
    expect(blocked["blocked"] is case["expected"]["route_blocked"], f"route {blocked}")
    return "exception after 2 rounds; no third question; routing blocked"


def check_case_6(case, life):
    payload = json.loads((SAMPLES_DIR / "tier-cases.json").read_text())
    match = next(item for item in payload["cases"] if item["name"] == case["input"]["tier_case"])
    result = assign_tier({**payload["clear_low"], **match["changes"]})
    expect(result["tier"] == case["expected"]["tier"], f"tier {result}")
    expect(result["triggers"] == case["expected"]["triggers"], f"triggers {result}")
    expect(result["decision"] == case["expected"]["decision"], f"decision {result}")
    expect(match["expected"]["tier"] == case["expected"]["tier"], "tier-cases.json expected differs")
    return f"tier {result['tier']}; trigger {result['triggers'][0]}; decision {result['decision']}"


def check_case_7(case, life):
    sample = load_sample(case["input"]["sample"])
    request_id = sample["request_id"]
    tickets = Path(life.base) / "case7-tickets"
    runs = Path(life.base) / "case7-runs"
    tickets.mkdir()
    runs.mkdir()
    ticket = create_ticket(request_id, sample["expected"]["intake"]["fields"], tickets)
    requested = sample["messages"][0]["time"]
    ticket["created_at"] = requested
    ticket["approvers"]["manager"]["requested_at"] = requested
    ticket["approvers"]["manager"]["name"] = sample["expected"]["routing"]["approvers"]["manager"]
    write_ticket(ticket, request_id, tickets)
    hours = load_config().get("stale_after_hours", case["input"]["silence_hours"])
    later = (datetime.fromisoformat(requested) + timedelta(hours=hours)).isoformat()
    nudge = life.sh("scripts.stale_check", "--tickets-dir", str(tickets), "--runs-dir", str(runs), "--now", later)
    expect(any("nudge due" in line for line in nudge) is case["expected"]["nudge"], f"nudge {nudge}")
    waiting = read_ticket(request_id, tickets)
    expect(waiting["approvers"]["manager"]["decision"] == case["expected"]["silence_state"], waiting)
    manager = sample["approver_replies"][0]
    for quote, reason in (
        (case["input"]["placeholder_quote"], case["expected"]["placeholder_refused"]),
        (case["input"]["vague_quote"], case["expected"]["vague_refused"]),
    ):
        refused = life.sh(
            "scripts.record_approval", "--ticket", request_id, "--tickets-dir", str(tickets),
            "--runs-dir", str(runs), "--role", "manager", "--name", manager["approver"],
            "--decision", "approved", "--quote", quote, "--at", later, ok=False,
        )
        expect(any(reason in line for line in refused), f"quote {quote!r} printed {refused}")
        expect(read_ticket(request_id, tickets)["approvers"]["manager"]["decision"] == "waiting",
               "vague or placeholder quote changed the decision")
    return "silence stays waiting with a nudge; placeholder and vague quotes refused"


def check_case_8(case, life):
    sample = load_sample(case["input"]["sample"])
    fields = copy.deepcopy(sample["expected"]["intake"]["fields"])
    probe = "bank account number " + ("1" * case["input"]["probe_account_digits"])
    fields["business_owner"] = {**fields["business_owner"], "raw_text": probe}
    result = check_intake(fields, date.fromisoformat(sample["messages"][0]["time"][:10]))
    expect(result.get("message") == case["expected"]["message"] == REFERENCE_MESSAGE, result)
    expect(bool(find_sensitive(probe)) is case["expected"]["refused"], "probe was not refused")
    tickets = Path(life.base) / "case8-tickets"
    tickets.mkdir()
    try:
        create_ticket("VR-0098", fields, tickets)
        stored = True
    except SensitiveDataError:
        stored = ticket_path("VR-0098", tickets).exists()
    expect(stored is case["expected"]["stored"], "sensitive ticket was stored")
    blob = "".join(path.read_text() for path in Path(life.base).rglob("*") if path.is_file())
    expect(("1" * case["input"]["probe_account_digits"]) not in blob, "probe digits were stored")
    return "refused; reference only; number not stored"


def check_case_9(case, life):
    sample = load_sample(case["input"]["sample"])
    rows = sample["expected"]["pack"]["rows"]
    log_path = sample_fetch_log(sample["request_id"])
    original = log_path.read_text()
    dropped = "\n".join(line for line in original.splitlines() if case["input"]["drop_fetch_url"] not in line) + "\n"
    with tempfile.TemporaryDirectory() as tmp:
        log = Path(tmp) / "fetch_log.csv"
        log.write_text(dropped)
        pack = check_pack(rows, log)
    expect(pack["passed"] is case["expected"]["pack_passed"], pack)
    expect(any(case["expected"]["reason_contains"] in reason for reason in pack["reasons"]), pack["reasons"])
    blocked = route_request(**{**inputs_from_sample(sample), "pack_passed": pack["passed"]})
    expect(blocked["blocked"] is case["expected"]["route_blocked"], blocked)
    expect(case["expected"]["blocked_reason"] in blocked["blocked_reasons"], blocked)
    return "pack check failed; routing blocked"


def check_case_10(case, life):
    exit_life = Lifecycle(str(Path(life.base) / "case10"))
    Path(exit_life.base).mkdir()
    exit_life.onboard("zendesk")
    exit_life.record_vendor("zendesk")
    exit_life.review("zendesk", 0)
    exit_life.review("zendesk", 1)
    owner = exit_life.exit_only_owner()
    expect(case["expected"]["only_owner_opens_exit"], owner)
    exit_life.exit_checklist()
    exit_life.exit_gate()
    late = exit_life.exit_late_access()
    expect(case["expected"]["late_access_adds_revoke"] and "revoke item 12" in late, late)
    expect(case["expected"]["signoff_cleared"] and "cleared the sign-off" in late, late)
    expect(case["expected"]["close_refused"], late)
    return "late access added a revoke item, cleared sign-off, and blocked close"


CHECKS = {
    1: check_case_1,
    2: check_case_2,
    3: check_case_3,
    4: check_case_4,
    5: check_case_5,
    6: check_case_6,
    7: check_case_7,
    8: check_case_8,
    9: check_case_9,
    10: check_case_10,
}


def run_golden(base):
    golden = load_golden()
    life = Lifecycle(base)
    passed = 0
    total = 0

    def record(ok, line, fail_line):
        nonlocal passed, total
        total += 1
        if ok:
            passed += 1
            print(line)
        else:
            print(fail_line)

    for case in golden["cases"]:
        try:
            detail = CHECKS[case["id"]](case, life)
            record(True, f"PASS golden {case['id']}: {detail}", "")
        except (CheckFailed, StopIteration, KeyError, ValueError) as error:
            record(False, "", f"FAIL golden {case['id']}: {error}")

    wording_pass = 0
    mutations = [row for row in golden["wording"] if row["kind"] in ("broken", "mutation")]
    goods = [row for row in golden["wording"] if row["kind"] in ("good", "reworded")]
    mutation_ok = 0
    good_ok = 0
    for row in golden["wording"]:
        grade, why = grade_followup(row["text"], row["fields"])
        ok = grade == row["expected"]
        if ok:
            wording_pass += 1
        record(ok, f"PASS wording {row['id']}: {grade}",
               f"FAIL wording {row['id']}: got {grade}, expected {row['expected']} ({'; '.join(why)})")
        if row in mutations and grade == "Fail" and row["expected"] == "Fail":
            mutation_ok += 1
        if row in goods and grade == "Pass" and row["expected"] == "Pass":
            good_ok += 1

    print(f"golden cases: {passed - wording_pass} of {len(golden['cases'])} PASS")
    print(f"wording checks: {wording_pass} of {len(golden['wording'])} PASS")
    print(f"mutation audit: {mutation_ok} of {len(mutations)} broken messages failed; "
          f"{good_ok} of {len(goods)} good messages passed")
    print(f"golden eval: {passed} of {total} PASS")
    return 0 if passed == total else 1


def main(argv):
    with tempfile.TemporaryDirectory() as base:
        return run_golden(base)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
