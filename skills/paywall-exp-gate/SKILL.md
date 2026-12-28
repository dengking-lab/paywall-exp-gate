---
name: paywall-exp-gate
description: Evaluate paywall and pricing A/B experiments offline with fixed-horizon frequentist math (SRM, two-proportion z-test, RPV delta, refund/churn guardrails, power check) to output SHIP, HOLD, or ROLL_BACK.
---

# paywall-exp-gate

Zero-dependency Python 3.10+ statistical decision gate for paywall and pricing experiments. Runs strictly offline with Python standard library `math` only.

## Offline Commands

Evaluate an experiment JSON file (exits `2` on `ROLL_BACK` or SRM failure `PEG101`, `0` otherwise):

```bash
python3 -m paywall_exp_gate evaluate experiment.json --format md --lang en
python3 -m paywall_exp_gate evaluate experiment.json --format json
python3 -m paywall_exp_gate evaluate experiment.json --format junit
```

Plan fixed-horizon sample size before launching an experiment:

```bash
python3 -m paywall_exp_gate plan --baseline 0.04 --mde 0.15 --alpha 0.05 --power 0.80 --format md
```

Run the read-only stdio MCP server:

```bash
python3 -m paywall_exp_gate mcp
```

## Rule Codes

| Code | Severity | Meaning | Verdict Effect |
| :--- | :--- | :--- | :--- |
| `PEG101` | high | Sample Ratio Mismatch (`p < 0.001` vs expected split) | `HOLD` (CLI exit `2`) |
| `PEG102` | high | Statistically significant negative RPV (or conversion) lift | `ROLL_BACK` (CLI exit `2`) |
| `PEG103` | high | Refund or churn rate regression above `max_guardrail_regression_pp` (default `+1.0 pp`) | `HOLD` (> threshold) or `ROLL_BACK` (>= `1.5x` threshold, CLI exit `2`) |
| `PEG104` | medium | Current visitors below planned fixed-horizon sample size per arm | `HOLD` (prevents premature `SHIP`) |

## Decision Matrix

- `HOLD` on SRM failure (`PEG101`) so biased traffic splits are investigated before reading lift.
- `ROLL_BACK` on significant RPV drop (`PEG102`) or severe guardrail regression (`PEG103` >= `1.5x` threshold).
- `HOLD` on mild guardrail regression (`PEG103`), underpowered peeking (`PEG104`), or inconclusive `p >= alpha`.
- `SHIP` only when SRM passes, sample size is adequately powered, guardrails are clean, and RPV lift is positive with `p < alpha`.

## Scope Caveat

This tool uses fixed-horizon frequentist formulas (chi-square SRM, two-proportion z-test, Welch-style RPV check). It does not replace sequential or Bayesian testing when peeking continuously before reaching planned sample size.
