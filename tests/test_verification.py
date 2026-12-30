"""Checks of each designed behaviour against values written out from the documents.

The tables below are typed from the text in data/documents, not read from rules.json.
"""
import contextlib
import copy
import io
import itertools
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import engine
import review

LM, DH, FD = "Line Manager", "Department Head", "Finance Director"
CFO, DM, IS = "Chief Financial Officer", "Depot Manager", "Information Security"
ROOT = engine.DATA.parent


def make(amount=1000, on="2025-08-01", category="services", site="Cairo Head Office", urgent=False, currency="EGP"):
    return {"request_id": "T", "title": "T", "site": site, "category": category, "urgent": urgent,
            "currency": currency, "events": [{"type": "submitted", "date": on, "amount": amount},
                                             {"type": "approved", "date": on}]}


class Policy(unittest.TestCase):
    def setUp(self):
        self.data = engine.load(with_edit=True)

    def route(self, memo="unsettled", **facts):
        return engine.review(self.data, make(**facts), memo_authority=memo)["route"]

    def test_both_sides_of_every_limit_in_every_revision(self):
        table = {
            "2025-03-01": [(50000, [LM], [LM, DH]), (250000, [LM, DH], [LM, DH, FD])],
            "2025-08-01": [(30000, [LM], [LM, DH]), (150000, [LM, DH], [LM, DH, FD]),
                           (500000, [LM, DH, FD], [LM, DH, FD, CFO])],
            "2026-03-01": [(30000, [LM], [LM, DH]), (120000, [LM, DH], [LM, DH, FD]),
                           (500000, [LM, DH, FD], [LM, DH, FD, CFO])],
        }
        for on, limits in table.items():
            for limit, at, above in limits:
                with self.subTest(on=on, limit=limit):
                    self.assertEqual(self.route(amount=limit, on=on), at)
                    self.assertEqual(self.route(amount=limit + 1, on=on), above)

    def test_first_and_last_day_of_each_revision(self):
        for on, amount, route in (("2025-01-01", 40000, [LM]), ("2025-06-30", 40000, [LM]),
                                  ("2025-07-01", 40000, [LM, DH]), ("2026-01-31", 135000, [LM, DH]),
                                  ("2026-02-01", 135000, [LM, DH, FD])):
            with self.subTest(on):
                self.assertEqual(self.route(amount=amount, on=on), route)

    def test_software_review_comes_first_in_every_revision(self):
        for on in ("2025-03-01", "2025-08-01", "2026-03-01"):
            with self.subTest(on):
                self.assertEqual(self.route(category="software", on=on), [IS, LM])

    def test_each_condition_of_the_exception(self):
        ok = dict(amount=100000, category="spare_parts", site="Alexandria Depot", urgent=True)
        self.assertEqual(self.route(**ok), [DM])
        for change in (dict(amount=100001), dict(category="services"),
                       dict(site="Cairo Head Office"), dict(urgent=False)):
            with self.subTest(change):
                self.assertEqual(self.route(**{**ok, **change}), [LM, DH])

    def test_each_condition_of_the_memo(self):
        ok = dict(amount=75000, category="it_hardware", on="2025-09-10")
        self.assertEqual(self.route("binding", **ok), [LM])
        self.assertEqual(self.route("advisory", **ok), [LM, DH])
        self.assertIsNone(self.route(**ok))
        for change in (dict(amount=75001), dict(category="services"), dict(on="2025-09-09")):
            with self.subTest(change):
                self.assertEqual(self.route("binding", **{**ok, **change}), [LM, DH])

    def test_every_combination_of_inputs_gives_a_complete_record(self):
        statuses = set()
        for amount, on, category, site, urgent, currency in itertools.product(
                (1, 30001, 75000, 100000, 135000, 500001),
                ("2024-12-31", "2025-03-09", "2025-09-10", "2025-12-31", "2026-02-01"),
                ("services", "software", "it_hardware", "spare_parts"),
                ("Cairo Head Office", "Alexandria Depot"), (False, True), ("EGP", "USD")):
            record = engine.review(self.data, make(amount, on, category, site, urgent, currency))
            statuses.add(record["status"])
            self.assertEqual(record["status"] == "decided", record["route"] is not None)
            self.assertEqual(record["status"] != "decided", bool(record["needs_answer"]))
            for item in record["evidence"]:
                self.assertEqual(item["quote"], self.data["clauses"][item["clause"]])
            for reading in record["readings"]:
                self.assertTrue(set(reading["rules_used"]) <= {e["clause"] for e in record["evidence"]})
                self.assertFalse(set(reading["rules_used"]) & set(reading["rules_rejected"]))
        self.assertEqual(statuses, {"decided", "disputed", "insufficient_information"})

    def test_any_difference_between_readings_names_a_question(self):
        keys = list(itertools.product(engine.DATE_BASES, engine.MEMO_POSITIONS))
        for routes in itertools.product("ab", repeat=len(keys)):
            readings = [{"date_basis": b, "memo_authority": m, "route": [r]} for (b, m), r in zip(keys, routes)]
            self.assertEqual(bool(engine.open_questions(readings)), len(set(routes)) > 1)

    def test_stops_when_limits_overlap(self):
        data = engine.load()
        extra = copy.deepcopy(next(r for r in data["rules"] if r["rule_id"] == "POL-PROC-r2:2.1"))
        data["rules"].append(extra)
        with self.assertRaises(engine.DataError):
            engine.review(data, make())


class CommandLine(unittest.TestCase):
    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(sys, "argv", ["review.py", *args]), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                review.main()
                code = 0
            except SystemExit as stop:
                code = stop.code
        return code, out.getvalue(), err.getvalue()

    def test_one_request_with_each_option(self):
        for args, status in (([], "disputed"), (["--date-basis", "submitted"], "decided"),
                             (["--memo-authority", "binding"], "disputed")):
            with self.subTest(args=args):
                code, out, _ = self.run_cli("--request", "PR-015", *args)
                self.assertEqual((code, json.loads(out)["status"]), (0, status))
        code, out, _ = self.run_cli("--request", "PR-020", "--with-edit")
        self.assertEqual(json.loads(out)["route"], [LM, DH, FD])

    def test_bad_arguments_are_refused(self):
        for args in (["--request", "PR-999"], ["--with-edit"], ["--date-basis", "approved"],
                     ["--memo-authority", "binding"]):
            with self.subTest(args=args):
                self.assertEqual(self.run_cli(*args)[0], 2)

    def test_full_run_writes_every_output(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(review, "OUT", Path(folder) / "out"):
            code, out, _ = self.run_cli()
            self.assertEqual(code, 0)
            self.assertEqual(sorted(p.name for p in review.OUT.iterdir()),
                             ["baseline.json", "date_approved.json", "date_submitted.json",
                              "first_version.json", "policy_edit.json", "summary.txt"])
            self.assertEqual(out, (review.OUT / "summary.txt").read_text(encoding="utf-8"))


class Validator(unittest.TestCase):
    def run_on(self, file=None, old=None, new=None):
        with tempfile.TemporaryDirectory() as folder:
            shutil.copy(ROOT / "validate_data.py", folder)
            shutil.copytree(engine.DATA, Path(folder) / "data")
            if file:
                path = Path(folder) / "data" / file
                text = path.read_text(encoding="utf-8")
                self.assertIn(old, text)
                path.write_text(text.replace(old, new, 1), encoding="utf-8")
            return subprocess.run([sys.executable, str(Path(folder) / "validate_data.py")],
                                  capture_output=True, text=True)

    def test_passes_on_the_real_data(self):
        self.assertEqual(self.run_on().returncode, 0)

    def test_catches_each_kind_of_mistake(self):
        for name, file, old, new, message in (
                ("metadata date", "documents.json", '"2024-12-10"', '"2024-12-11"', "issue date differs"),
                ("clause text", "documents/POL-PROC-r2.md", "EGP 30,000 are", "EGP 35,000 are", "quote does not match"),
                ("rule limit", "rules.json", '"amount_lte": 50000', '"amount_lte": 50001', "not in quote"),
                ("extra edit", "edits/POL-PROC-r3.md", "of any value", "of every value", "unexpected clauses"),
                ("event order", "requests.json", '"2025-03-06"', '"2025-03-01"', "out of order"),
                ("label status", "expected/baseline.json", '"decided"', '"disputed"', "status disagrees"),
                ("label citation", "expected/baseline.json", "POL-PROC-r1:2.1", "POL-PROC-r1:9.9", "cites missing clause")):
            with self.subTest(name):
                result = self.run_on(file, old, new)
                self.assertEqual(result.returncode, 1)
                self.assertIn(message, result.stdout)


if __name__ == "__main__":
    unittest.main()
