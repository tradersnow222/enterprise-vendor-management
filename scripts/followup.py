import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

from scripts.approvals import load_config
from scripts.intake_check import check_intake
from scripts.samples import load_sample
from scripts.sensitive import REFERENCE_MESSAGE

EXAMPLE = "example: python3 -m scripts.followup --fields fields.json --today 2026-10-09 --rounds 0"
MAX_ROUNDS = 2
QUESTIONS = {
    "vendor_legal_name": "What is the vendor's legal company name?",
    "website": "What is the vendor's website address?",
    "business_owner": "Who is the business owner? Please give a named person, not a team.",
    "target_start_date": "What date should the vendor start, as YYYY-MM-DD?",
}


def question_for(field, sensitive=False, config=None):
    if sensitive:
        return REFERENCE_MESSAGE
    config = config or load_config()
    rule = config.get("data_sensitivity") or {}
    if field == rule.get("intake_field", "touches_customer_data"):
        template = rule.get("question") or "Will this vendor touch {company_name} customer data, yes or no?"
        return template.format(company_name=config.get("company_name", "the company"))
    return QUESTIONS[field]


def pick_followups(intake_result, rounds_done, config=None):
    if intake_result["complete"]:
        return {"questions": [], "exception": False}
    if not intake_result["ask_for"] and not intake_result["confirm"]:
        return {"questions": [], "exception": False}
    if rounds_done >= MAX_ROUNDS:
        return {"questions": [], "exception": True}
    sensitive = set(intake_result.get("sensitive") or [])
    questions = [
        {"field": field, "kind": kind, "question": question_for(field, field in sensitive, config)}
        for kind, key in (("ask", "ask_for"), ("confirm", "confirm"))
        for field in intake_result[key]
    ]
    return {"questions": questions, "exception": False}


DATE_WORDS = r"(date|when|calendar|yyyy|start)"
DATA_WORDS = r"(customer data|customer information|touch|hold)"
OWNER_WORDS = r"(owner|own this|own the)"
WEBSITE_WORDS = r"(website|site address|url)"
OPTIONAL = r"(seats|how long|pilot length|budget|department|cost|price range|pricing)"
ROUTED = r"(sent it to|sending it to|forwarded|routed|i've sent|i have sent|send it to|passed this along|passed along|passing this along)"
LEGAL = r"(legal (company )?name|legal entity)"
SPLIT = re.compile(r"(^|\n)\s*-{3,}\s*(\n|$)")


def grade_followup(text, fields):
    """Pass or Fail a follow-up message against the wording rules. No model call."""
    lowered = (text or "").lower()
    missing = set(fields or [])
    fails = []
    if "business_owner" in missing:
        if not re.search(OWNER_WORDS, lowered):
            fails.append("does not ask for the owner")
        if "named person" not in lowered:
            fails.append("does not say it needs a named person")
    if "target_start_date" in missing and not re.search(DATE_WORDS, lowered):
        fails.append("does not ask for the start date")
    if "touches_customer_data" in missing and not re.search(DATA_WORDS, lowered):
        fails.append("does not ask to confirm customer data")
    if "website" in missing and not re.search(WEBSITE_WORDS, lowered):
        fails.append("does not ask for the website")
    if "vendor_legal_name" in missing and not re.search(LEGAL, lowered):
        fails.append("does not ask for the legal name")
    if "business_owner" not in missing and re.search(OWNER_WORDS, lowered):
        fails.append("asks about owner that was not missing")
    if re.search(OPTIONAL, lowered):
        fails.append("asks an optional question")
    if re.search(ROUTED, lowered):
        fails.append("says it routed before intake was complete")
    if "vendor_legal_name" not in missing and re.search(LEGAL, lowered):
        fails.append("re-asks the legal name")
    if SPLIT.search(text or "") or "\n\n" in (text or ""):
        fails.append("split across two messages")
    return ("Fail" if fails else "Pass"), fails


def usage_error(message):
    print(f"{message}\n{EXAMPLE}", file=sys.stderr)
    return 2


def main(argv):
    parser = argparse.ArgumentParser(description="Pick follow-up questions for a sample request or a fields file.")
    parser.add_argument("sample", nargs="?", help="sample short name or request id, e.g. asana or VR-0003")
    parser.add_argument("--fields", help="path to a fields JSON file in the intake-policy.mdc shape")
    parser.add_argument("--today", type=date.fromisoformat, default=date.today(), help="YYYY-MM-DD")
    parser.add_argument("--rounds", type=int, default=0, help="follow-up rounds already done")
    args = parser.parse_args(argv)
    if args.sample and args.fields:
        return usage_error("give a sample name or --fields, not both")
    if args.fields:
        if not Path(args.fields).is_file():
            return usage_error(f"no fields file at {args.fields}")
        result = check_intake(json.loads(Path(args.fields).read_text()), args.today)
        print(json.dumps({**result, **pick_followups(result, args.rounds)}))
        return 0
    if not args.sample:
        print("usage: python3 -m scripts.followup <sample name or request id>", file=sys.stderr)
        return 2
    sample = load_sample(args.sample)
    today = date.fromisoformat(sample["messages"][0]["time"][:10])
    picked = pick_followups(check_intake(sample["expected"]["intake"]["fields"], today), 0)
    asked = "; ".join(f"{q['field']}: {q['question']}" for q in picked["questions"])
    print(f"{sample['request_id']}: follow-up questions: {asked or 'none'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
