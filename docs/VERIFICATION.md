# Verification

These checks were written and run with an AI assistant. They show that the code follows the design, not that the design is what the operations team wants.

## Run the checks

```bash
python3 validate_data.py
```

```bash
python3 -m unittest
```

The interface tests are skipped unless Streamlit is installed. The browser check needs Node, Playwright and a running interface (`streamlit run app.py --server.port 8599`):

```bash
node tests/browser_check.js
```

## What covers each behaviour

| Behaviour | Check |
|---|---|
| All 24 routes, statuses, open questions and citations | `test_engine.Labels.test_baseline` |
| Policy edit changes only the expected requests | `test_engine.Labels.test_policy_edit` |
| Both sides of every value limit in all three revisions | `test_verification.Policy` |
| First and last day of revisions and of the exception | `test_verification.Policy`, `test_engine.Engine` |
| Each condition of the exception and of the memo | `test_verification.Policy` |
| Software needs Information Security first | `test_verification.Policy` |
| Every declined case | `test_engine.Engine`, `test_verification.Policy` |
| Any difference between readings raises a question | `test_verification.Policy` |
| Complete, correctly quoted records across 960 input combinations | `test_verification.Policy` |
| Stops on a changed clause or overlapping limits | `test_engine.Engine`, `test_verification.Policy` |
| Engine works without the expected answers | `test_engine.Engine` |
| First version wrongly disputes PR-011 | `test_engine.Engine` |
| Command line options, refusals and output files | `test_verification.CommandLine` |
| Saved outputs are reproducible | `test_engine.Outputs` |
| Data validator passes good data and rejects seven kinds of mistake | `test_verification.Validator` |
| Interface decisions, comparisons, forms, filters and errors | `test_app` |
| Row selection, tabs, download and navigation | `browser_check.js` |

## Results on 30 December 2026

- All tests and the browser check passed on Linux.
- Branch coverage was 99% for `engine.py` and `app.py`, and 98% for `review.py`. Row selection in the interface is covered by the browser check, which coverage does not count. `validate_data.py` was 95% when run on the real data.
- 18 deliberate mistakes were planted in `engine.py`, one at a time, including wrong limit boundaries and an ignored site. The engine and verification tests caught all 18.

## Not verified

- `run.bat` has not been run on Windows. Its install and start steps were repeated by hand on Linux.
- Nothing was run on macOS.
- The expected answers, the tests and the code came from the same AI assistant, so a shared misreading of a policy would pass every test. Only an independent reading by a person can find that.
- `data/rules.json` was written from the documents. The checks compare quotes and amounts, not the full meaning of each clause.
- The interface's appearance was checked by screenshot at one desktop width only.
