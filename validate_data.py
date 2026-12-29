"""Check that the synthetic data is internally consistent. Standard library only.

This checks the inputs and labels. It does not decide any purchase request.
"""
import json
import re
import sys
from datetime import date
from pathlib import Path

DATA = Path(__file__).parent / "data"
errors = []


def check(ok, message):
    if not ok:
        errors.append(message)


def load(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def clauses(doc):
    text = (DATA / doc["file"]).read_text(encoding="utf-8")
    return dict(re.findall(r"^\*\*([\d.]+)\*\* (.+)$", text, re.M))


edit = load("edits/r3-edit.json")
docs = {d["doc_id"]: d for d in load("documents.json") + [edit["document"]]}
rules = load("rules.json") + edit["rules"]
requests = load("requests.json")
baseline = load("expected/baseline.json")
after = load("expected/after_edit.json")
settings = load("settings.json")
text = {doc_id: clauses(d) for doc_id, d in docs.items()}

# Document metadata must match what the document itself says.
for doc_id, d in docs.items():
    body = (DATA / d["file"]).read_text(encoding="utf-8")
    check(f"Issued: {d['issued']}" in body, f"{doc_id}: issue date differs from text")
    if d["kind"] != "memo":
        check(f"Effective from: {d['effective_from']}" in body, f"{doc_id}: effective date differs from text")
    if d["effective_to"]:
        check(f"Effective to: {d['effective_to']}" in body, f"{doc_id}: end date differs from text")

# Every rule must quote its clause word for word, and its limits must appear there.
check(len({r["rule_id"] for r in rules}) == len(rules), "duplicate rule_id")
for r in rules:
    clause = text[r["doc_id"]].get(r["clause"])
    check(clause == r["quote"], f"{r['rule_id']}: quote does not match the document")
    for key in ("amount_gt", "amount_lte"):
        if key in r["when"]:
            check(f"EGP {r['when'][key]:,}" in r["quote"], f"{r['rule_id']}: {key} not in quote")
    for role in r["effect"].get("route", []) + [r["effect"].get("add_first", "")]:
        check(role in r["quote"], f"{r['rule_id']}: {role} not in quote")

# Policy value bands must have no gaps and no overlaps.
for doc_id, d in docs.items():
    if d["kind"] == "policy":
        bands = [r["when"] for r in rules if r["doc_id"] == doc_id and r["kind"] == "base_route"]
        check("amount_gt" not in bands[0] and "amount_lte" not in bands[-1], f"{doc_id}: bands not open-ended")
        for low, high in zip(bands, bands[1:]):
            check(low["amount_lte"] == high["amount_gt"], f"{doc_id}: gap or overlap between bands")

# The policy edit must change clause 1.2 (dates), 2.2 and 2.3, and nothing else.
r2, r3 = text["POL-PROC-r2"], text["POL-PROC-r3"]
changed = {c for c in r2.keys() | r3.keys() if r2.get(c) != r3.get(c)}
check(changed == {"1.2", "2.2", "2.3"}, f"edit touches unexpected clauses: {sorted(changed)}")

# Request histories must be complete and in date order.
ids = [r["request_id"] for r in requests]
check(len(set(ids)) == len(ids), "duplicate request_id")
for r in requests:
    dates = [date.fromisoformat(e["date"]) for e in r["events"]]
    check(r["events"][0]["type"] == "submitted", f"{r['request_id']}: first event is not submission")
    check(dates == sorted(dates), f"{r['request_id']}: events out of order")
    check(dates[-1] <= date.fromisoformat(settings["as_of"]), f"{r['request_id']}: event after as_of")

# Labels must cover every request, cite real clauses and agree with their own readings.
check([e["request_id"] for e in baseline] == ids, "baseline labels do not match requests")
for e in baseline + after["route_or_status_changes"]:
    for cite in e["must_cite"]:
        doc_id, clause = cite.split(":")
        check(clause in text.get(doc_id, {}), f"{e['request_id']}: cites missing clause {cite}")
    if e["readings"] is None:
        check(e["status"] == "insufficient_information", f"{e['request_id']}: readings missing")
        continue
    routes = {tuple(route) for basis in e["readings"].values() for route in basis.values()}
    check((len(routes) == 1) == (e["status"] == "decided"), f"{e['request_id']}: status disagrees with readings")
    if e["status"] == "decided":
        check(routes == {tuple(e["route"])}, f"{e['request_id']}: route disagrees with readings")

if errors:
    print("\n".join(errors))
    sys.exit(1)
counts = {}
for e in baseline:
    counts[e["status"]] = counts.get(e["status"], 0) + 1
print(f"OK: {len(docs)} documents, {len(rules)} rules, {len(requests)} requests")
print("Baseline labels:", ", ".join(f"{n} {s}" for s, n in counts.items()))
