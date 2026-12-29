# Procurement approval review

A prototype that reviews purchase requests against policies that change over time. It returns the approval route with the text it relied on, and declines to decide when the policy leaves the answer open.

**Status:** the synthetic data and the design are done. The decision engine is not built yet.

Check the data (Python 3, no packages needed):

```bash
python3 validate_data.py
```

- [docs/DESIGN.md](docs/DESIGN.md): how decisions are made, and what is still open
- `data/`: documents, rules, requests and expected answers

All companies, people, amounts and policies are invented.
