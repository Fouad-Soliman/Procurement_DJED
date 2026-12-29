# Design

## The approach

The hard part of this problem is not finding the right document. It is knowing which rule applies when the team has not agreed on two things:

1. **Date precedence.** Does the submission, amendment or approval date decide which rules apply?
2. **Memo authority.** Does the memo change the policy, or is it only advice?

The engine works out the route under every open reading: three dates and two memo positions, so six in all.

- If all readings give the same route, the request is **decided**.
- If they differ, it is **disputed**. The engine returns each route, the readings that lead to it, and the question a person must settle.
- If a needed fact is missing, there is **insufficient information**.

Once the team settles a question, they set it in `data/settings.json`, and the engine uses only the matching readings.

Decisions use plain code and no language model, so a run can be reproduced offline. A model could help draft `rules.json` from new documents. A person would review the draft, and the validator would check that each quote matches its document.

## The data

The company is the fictional Karnak Industrial Services, with a Cairo head office and an Alexandria depot.

| File | Contents |
|---|---|
| `data/documents/` | Policy revisions 1 and 2, the Alexandria exception and the IT hardware memo |
| `data/documents.json` | Dates, status and source of each document |
| `data/rules.json` | Each clause the engine uses, as conditions and a word-for-word quote |
| `data/requests.json` | 24 requests, each with its dated history |
| `data/settings.json` | The two open questions and the fixed `as_of` date |
| `data/edits/` | Revision 3, kept apart so it can be switched on for the edit demo |
| `data/expected/` | Expected answers before and after the edit, for tests only |

The engine must never read `data/expected/`.

### Policy limits

| Route | Revision 1, from 1 Jan 2025 | Revision 2, from 1 Jul 2025 | Revision 3 (edit), from 1 Feb 2026 |
|---|---|---|---|
| Line Manager | up to 50,000 | up to 30,000 | up to 30,000 |
| + Department Head | up to 250,000 | up to 150,000 | up to **120,000** |
| + Finance Director | above 250,000 | up to 500,000 | up to 500,000 |
| + Chief Financial Officer | not used | above 500,000 | above 500,000 |

Amounts are in EGP. Software always needs Information Security review first.

- **Alexandria exception:** the Depot Manager alone approves urgent spare parts up to 100,000, from 10 March to 31 December 2025.
- **Memo, 10 September 2025:** IT hardware up to 75,000 can skip the Department Head. It is sent "on behalf of" the Finance Directorate, which issues policy changes, but nobody signed it and it is not a numbered revision.

### What the requests cover

| Purpose | Requests |
|---|---|
| Plain decisions, including a value exactly on a limit | PR-001 to PR-005 |
| Local exception: one match, two near misses | PR-006 to PR-008 |
| Disputed because of the date | PR-009, PR-010, PR-016 |
| Dates cross a revision but the route is the same | PR-011 |
| Memo: disputed, no effect, out of range | PR-012, PR-013, PR-014 |
| Both questions open at once | PR-015 |
| Missing currency rule | PR-017 |
| Value rises after approval | PR-018 |
| Policy edit: affected and unaffected | PR-003, PR-019 to PR-024 |

At baseline, 17 are decided, 6 are disputed and 1 has insufficient information.

## Demonstrations

**An assumption that changes the outcome.** Run with `date_basis` set to `submitted`, then `approved`:

| Request | `submitted` | `approved` |
|---|---|---|
| PR-009 | Line Manager | Line Manager, Department Head |
| PR-010 | Line Manager | Line Manager, Department Head |
| PR-015 | Line Manager, Department Head | Disputed: memo authority |
| PR-016 | Depot Manager | Line Manager, Department Head |

**A policy edit with limited effect.** Revision 3 lowers one limit from 150,000 to 120,000. It is a new dated revision, so past decisions stay as they were.

- PR-020 and PR-023 gain the Finance Director.
- PR-021 goes from decided to disputed, because it was submitted before the edit and approved after it.
- PR-018, PR-022 and PR-024 keep their status and routes, with Revision 3 added to or replacing the evidence.
- The other 18 requests do not change at all.

**A case that challenged the first approach.** The first version called a dispute whenever the readings relied on different clauses. PR-011 crosses revisions, yet every reading gives the same route. The README reports what happened.

## Choices made

- One date basis applies to all documents, including the exception and the memo.
- The route uses the latest value of the request. The date basis only selects the rules.
- With no amendment, the amendment date is the submission date.
- With no approval yet, the approval date is `as_of`, 31 March 2026.
- If the value rises after approval, clause 5.2 makes it a new request submitted on that date. It has no approval yet, so its approval date is `as_of`.
- "With immediate effect" in the memo means its issue date.
- If the memo is binding, it also applies to clause 2.2 of Revision 3. The memo names the clause but not a revision.
- An exception or memo replaces only the section or clause it names. Information Security review still applies.

## Decision record

To let a reviewer challenge a decision later, each output holds:

- the request history and settings used
- every reading, with its date, document revision and route
- each clause relied on, quoted word for word
- rules that were considered and rejected, with the reason
- a hash of the input files, to show if anything has changed since

## Code

| File | Purpose |
|---|---|
| `engine.py` | Loads the inputs and decides requests |
| `review.py` | Runs the scenarios and writes `outputs/` |
| `app.py` | Optional Streamlit interface. It displays decisions from `engine.py` and makes none itself |
| `validate_data.py` | Checks the data and labels |
| `tests/` | Compares the engine with the labels and tests the cases it declines |
