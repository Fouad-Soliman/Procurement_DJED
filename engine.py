"""Work out approval routes under every reading of the policy that is still open.

Plain rules only: no language model, no network, no clock.
"""
import hashlib
import json
import re
from pathlib import Path

DATA = Path(__file__).parent / "data"
DATE_BASES = ("submitted", "last_amended", "approved")
MEMO_POSITIONS = ("advisory", "binding")

QUESTIONS = {
    "date_basis": "Which date decides the rules: submission, last amendment or approval?",
    "memo_authority": "Does the memo change the policy, or is it only advice?",
    "currency_conversion": "The policy sets limits in EGP. Which exchange rate and date apply?",
    "no_policy_in_force": "No policy revision was in force on at least one possible date. What applies?",
    "amended_after_approval": "The request changed after approval and the policy does not cover this. Does the approval stand?",
    "overlapping_replacements": "More than one exception or memo replaces the same clause. Which one applies?",
}


class DataError(Exception):
    """The input files disagree with each other, so no decision is safe."""


class Declined(Exception):
    """The documents do not settle this request. Carries a key from QUESTIONS."""


def load(with_edit=False, data=DATA):
    """Read the inputs, checking every rule still quotes its document exactly."""
    hashes = {}

    def read(name):
        text = (data / name).read_text(encoding="utf-8")
        hashes[name] = hashlib.sha256(text.encode("utf-8")).hexdigest()
        return text

    documents = json.loads(read("documents.json"))
    rules = json.loads(read("rules.json"))
    if with_edit:
        edit = json.loads(read("edits/r3-edit.json"))
        documents.append(edit["document"])
        rules += edit["rules"]
    clauses = {}
    for doc in documents:
        for number, text in re.findall(r"^\*\*([\d.]+)\*\* (.+)$", read(doc["file"]), re.M):
            clauses[f"{doc['doc_id']}:{number}"] = text
    for rule in rules:
        if clauses.get(rule["rule_id"]) != rule["quote"]:
            raise DataError(f"{rule['rule_id']}: rule quote does not match the document")
    return {
        "documents": documents,
        "rules": rules,
        "clauses": clauses,
        "requests": json.loads(read("requests.json")),
        "settings": json.loads(read("settings.json")),
        "input_hashes": hashes,
    }


def not_in_force(doc, on):
    """Return why a document does not apply on a date, or None if it does."""
    if on < doc["effective_from"]:
        return f"not in force until {doc['effective_from']}"
    if doc["effective_to"] and on > doc["effective_to"]:
        return f"ended on {doc['effective_to']}"
    return None


def policy_on(data, on):
    policies = [d for d in data["documents"] if d["kind"] == "policy" and not not_in_force(d, on)]
    if not policies:
        raise Declined("no_policy_in_force")
    return max(policies, key=lambda d: d["effective_from"])


def mismatch(rule, facts):
    """Return why a rule does not fit the request, or None if it does."""
    when = rule["when"]
    if "amount_gt" in when and facts["amount"] <= when["amount_gt"]:
        return f"value {facts['amount']:,} is not above {when['amount_gt']:,}"
    if "amount_lte" in when and facts["amount"] > when["amount_lte"]:
        return f"value {facts['amount']:,} is above {when['amount_lte']:,}"
    for key in ("site", "category", "urgent"):
        if key in when and facts[key] != when[key]:
            return f"{key} is {json.dumps(facts[key])}, rule needs {json.dumps(when[key])}"
    return None


def read_history(data, request, as_of):
    """Turn the event history into the current value and the three possible dates."""
    amount = submitted = amended = approved = None
    cites, notes = [], []
    for event in request["events"]:
        on = event["date"]
        if event["type"] == "submitted":
            submitted, amount = on, event["amount"]
        elif event["type"] == "approved":
            approved = on
        elif event["type"] == "amended":
            if approved:
                clause = next((r for r in data["rules"] if r["kind"] == "restart_on_increase"
                               and r["doc_id"] == policy_on(data, on)["doc_id"]), None)
                if not clause or event["amount"] <= amount:
                    raise Declined("amended_after_approval")
                cites.append(clause["rule_id"])
                notes.append(f"Value rose after approval on {approved}. Treated as a new request submitted on {on}.")
                submitted, amended, approved = on, None, None
            else:
                amended = on
            amount = event["amount"]
    if not approved:
        notes.append(f"Not yet approved. The approval reading uses the as_of date, {as_of}.")
    dates = {"submitted": submitted, "last_amended": amended or submitted, "approved": approved or as_of}
    return amount, dates, cites, notes


def read_rules(data, facts, on, memo_position):
    """Apply the documents in force on one date. Returns route, rules used and rules rejected."""
    policy = policy_on(data, on)
    policy_rules = [r for r in data["rules"] if r["doc_id"] == policy["doc_id"]]
    rejected = {}

    def fits(rule):
        reason = mismatch(rule, facts)
        if reason:
            rejected[rule["rule_id"]] = reason
        return not reason

    base = [r for r in policy_rules if r["kind"] == "base_route" and fits(r)]
    if len(base) != 1:
        raise DataError(f"{policy['doc_id']}: {len(base)} approval limits fit value {facts['amount']}")
    base = base[0]

    replacements = []
    for doc in data["documents"]:
        for rule in data["rules"]:
            if rule["doc_id"] != doc["doc_id"] or rule["kind"] != "replacement_route":
                continue
            reason = not_in_force(doc, on)
            section = base["clause"].split(".")[0]
            if reason:
                rejected[rule["rule_id"]] = reason
            elif not fits(rule):
                pass
            elif rule["replaces"] not in (base["clause"], section):
                rejected[rule["rule_id"]] = f"replaces clause {rule['replaces']}, but clause {base['clause']} applies"
            elif doc["kind"] == "memo" and memo_position == "advisory":
                rejected[rule["rule_id"]] = "memo read as advice only"
            else:
                replacements.append((doc, rule))
    if len(replacements) > 1:
        raise Declined("overlapping_replacements")

    if replacements:
        doc, chosen = replacements[0]
        rejected[base["rule_id"]] = f"replaced by {chosen['rule_id']}"
        used = [chosen["rule_id"]]
        if doc["kind"] == "local_exception":
            used += [r["rule_id"] for r in policy_rules if r["kind"] == "exception_authority"]
    else:
        chosen, used = base, [base["rule_id"]]

    route = list(chosen["effect"]["route"])
    for rule in policy_rules:
        if rule["kind"] == "additional_step" and fits(rule):
            route.insert(0, rule["effect"]["add_first"])
            used.append(rule["rule_id"])
    return {"policy_in_force": policy["doc_id"], "route": route, "rules_used": used, "rules_rejected": rejected}


def open_questions(readings):
    """Name the questions that change the route, looking at one question at a time."""
    route = {(r["date_basis"], r["memo_authority"]): r["route"] for r in readings}
    bases = {b for b, _ in route}
    memos = {m for _, m in route}
    found = []
    if any(len({tuple(route[b, m]) for b in bases}) > 1 for m in memos):
        found.append("date_basis")
    if any(len({tuple(route[b, m]) for m in memos}) > 1 for b in bases):
        found.append("memo_authority")
    return found


def review(data, request, date_basis="unsettled", memo_authority="unsettled", conclude=None):
    """Review one request and return a record a person can challenge later."""
    as_of = data["settings"]["as_of"]
    bases = DATE_BASES if date_basis == "unsettled" else (date_basis,)
    memos = MEMO_POSITIONS if memo_authority == "unsettled" else (memo_authority,)
    readings, cites, notes = [], [], []
    try:
        if request["currency"] != "EGP":
            # Declined before any reading, so cite the policy in force at submission.
            cites = [policy_on(data, request["events"][0]["date"])["doc_id"] + ":1.1"]
            raise Declined("currency_conversion")
        amount, dates, cites, notes = read_history(data, request, as_of)
        facts = {"amount": amount, **{k: request[k] for k in ("site", "category", "urgent")}}
        for basis in bases:
            for memo in memos:
                result = read_rules(data, facts, dates[basis], memo)
                readings.append({"date_basis": basis, "date": dates[basis], "memo_authority": memo, **result})
        status, unsettled = (conclude or conclude_by_route)(readings)
    except Declined as reason:
        status, unsettled, readings = "insufficient_information", [str(reason)], []

    for reading in readings:
        cites = cites + reading["rules_used"]
    return {
        "request_id": request["request_id"],
        "title": request["title"],
        "status": status,
        "route": readings[0]["route"] if status == "decided" else None,
        "needs_answer": [{"question": q, "text": QUESTIONS[q]} for q in unsettled],
        "evidence": [{"clause": c, "quote": data["clauses"][c]} for c in dict.fromkeys(cites)],
        "notes": notes,
        "readings": readings,
        "request": request,
    }


def conclude_by_rules(readings):
    """First version, kept for comparison: a dispute whenever readings rely on different rules."""
    if len({tuple(r["rules_used"]) for r in readings}) == 1:
        return "decided", []
    return "disputed", open_questions(readings)


def conclude_by_route(readings):
    """Current version: a dispute only when the readings give different routes."""
    unsettled = open_questions(readings)
    return ("disputed", unsettled) if unsettled else ("decided", [])
