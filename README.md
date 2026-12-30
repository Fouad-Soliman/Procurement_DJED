# Procurement approval review

This prototype reviews purchase requests against policies that change over time. It returns the approval route with the exact text it relied on, and declines to decide when the policy leaves the answer open.

It uses plain rules, with no language model or network access. All companies, people, amounts and policies are invented.

## Run it

You need Python 3.10 or later and no packages.

```bash
python3 review.py
```

This prints a summary and rewrites `outputs/`. The files should come out identical to the committed ones.

See the full record for one request:

```bash
python3 review.py --request PR-015
```

Add `--date-basis approved`, `--memo-authority binding` or `--with-edit` to try other choices.

## Interface

The interface is optional. It needs Python 3.11 or later and Streamlit, and once installed it runs offline.

On Windows, double-click `run.bat`. It installs the requirements into a local `.venv` folder the first time, then opens the interface in your browser. Python must already be installed.

On any system, you can run the steps yourself:

```bash
pip install -r requirements-ui.txt
```

```bash
streamlit run app.py
```

- **Requests:** each decision with its citations, timeline, every reading, rules not used and a record to download. The sidebar shows what happens if the team settles a question.
- **Comparisons:** the policy edit, the deciding date, the memo's authority and the first version.
- **Try a request:** enter your own values and dates.
- **Documents:** the full text of each source.

Add `?request=PR-011` to the address to open one request directly.

## Checks

Run the tests. The interface tests are skipped if Streamlit is not installed:

```bash
python3 -m unittest
```

Check the input data and labels:

```bash
python3 validate_data.py
```

[docs/VERIFICATION.md](docs/VERIFICATION.md) maps each behaviour to the check that covers it, and lists what was not checked.

## How it decides

The team has not settled which date decides the rules, or whether the memo is binding. The engine works out the route under all six combinations: submission, amendment or approval date, with the memo binding or advisory.

| Result | When | Baseline count |
|---|---|---|
| Decided | Every combination gives the same route | 17 |
| Disputed | The routes differ | 6 |
| Insufficient information | The documents do not cover the case | 1 |

Each record keeps the request history, every combination tried, the clauses quoted word for word, and the reason each other rule was rejected. The output file also holds a hash of every input file. This lets a reviewer challenge a decision later.

[docs/DESIGN.md](docs/DESIGN.md) lists the choices made and describes the data.

## Where it declines to decide

- The date or the memo's authority changes the route. It shows each route and the question to settle.
- The request is not in EGP, because no document gives a conversion rule (PR-017).
- No policy was in force on one of the possible dates.
- The request changed after approval in a way the policy does not cover.
- Two exceptions or memos replace the same clause.

If a rule no longer matches the text of its document, the engine stops with an error.

## An assumption that changes the outcome

Which date decides the rules? Saved in `outputs/date_submitted.json` and `outputs/date_approved.json`:

| Request | Submission date | Approval date |
|---|---|---|
| PR-009 | Line Manager | Line Manager, Department Head |
| PR-010 | Line Manager | Line Manager, Department Head |
| PR-015 | Line Manager, Department Head | Disputed: memo authority |
| PR-016 | Depot Manager | Line Manager, Department Head |

The other 20 requests have the same outcome either way.

## A policy edit with limited effect

Revision 3 lowers the clause 2.2 limit from EGP 150,000 to EGP 120,000 from 1 February 2026. Compare `outputs/baseline.json` with `outputs/policy_edit.json`:

| Request | Before | After | Why |
|---|---|---|---|
| PR-020, PR-023 | Line Manager, Department Head | Adds Finance Director | 135,000, wholly after the edit |
| PR-021 | Line Manager, Department Head | Disputed: date | 135,000, submitted before the edit and approved after |
| PR-018, PR-022, PR-024 | No change in outcome | No change in outcome | Revision 3 is now part of the evidence |

The other 18 decisions are identical. They include PR-003 and PR-019, which have the same 135,000 value but were settled before the edit.

## A case that challenged the first approach

PR-011 was submitted under Revision 1 for EGP 45,000, then amended to EGP 140,000 and approved under Revision 2.

- **First version:** it reported a dispute whenever the combinations relied on different clauses. PR-011 came out as disputed, but with no question for anyone to answer.
- **Change:** the engine now compares routes instead of clauses. PR-011 is decided as Line Manager, Department Head, and both clauses are still cited.

The first version is kept in the code as `conclude_by_rules`, and its results are in `outputs/first_version.json`. PR-011 is the only request where the two versions differ at baseline.

## Use of AI

The code, data and documents were drafted with an AI assistant.

**TODO before submitting:** describe one AI suggestion you checked yourself, what you observed, and what you kept or corrected.

## Limits

- `data/rules.json` was written from the documents, not extracted automatically. The checks confirm the quotes and amounts, but a person must confirm each rule means what its clause says.
- Requests can only change in value, not in site or category.
- It does not compare the route with who actually approved the request.
