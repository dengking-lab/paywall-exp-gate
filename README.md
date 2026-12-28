# paywall-exp-gate

Zero-dependency frequentist paywall & pricing A/B experiment statistical decision gate (**SHIP** / **HOLD** / **ROLL_BACK**), built with pure Python 3.10+ stdlib `math` only.

Inspired by [`adaptyteam/paywall-expert`](https://github.com/adaptyteam/paywall-expert) (MIT), bringing revenue-first pricing experiment checks into a repeatable local CLI, read-only stdio MCP server, Agent Skill, and zero-upload interactive web calculator.

## Features

- **Zero runtime dependencies**: Pure Python 3.10+ standard library (`math`, `json`, `xml.etree.ElementTree`).
- **Sample Ratio Mismatch (`PEG101`)**: Chi-square goodness-of-fit (`1 df`, exact p-value via `math.erfc(math.sqrt(chi2 / 2.0))`) against expected split (default `50/50`). Fails with `HOLD` and CLI exit code `2` when `p < 0.001`.
- **Two-proportion z-test**: Control vs variant conversion rates, absolute lift, relative lift, exact two-sided p-value via `math.erfc`, and Wald 95% CI.
- **RPV & Monthly Revenue Impact (`PEG102`)**: Evaluates revenue-per-visitor using `control_price`/`variant_price` (or optional `control_revenue`/`variant_revenue`), projects monthly and annualized revenue impact from `monthly_visitors`, and triggers `ROLL_BACK` on statistically significant RPV drop.
- **Guardrails (`PEG103`)**: Checks `refund_rate` and `churn_rate` against `max_guardrail_regression_pp` (default `+1.0 pp`). Breaches `> threshold` trigger `HOLD`; severe spikes `>= 1.5x threshold` trigger `ROLL_BACK` (exit code `2`).
- **Power / Peeking Gate (`PEG104`)**: Computes fixed-horizon required visitors per arm (`alpha=0.05`, `power=0.80`, target MDE) and warns `HOLD` when underpowered instead of shipping early.
- **4-in-1 Bundle**: CLI (`md` / `json` / `junit`, EN & ZH), read-only stdio MCP server (`2025-03-26`), `skills/paywall-exp-gate/SKILL.md`, and zero-CDN bilingual calculator in `site/index.html`.

> **Caveat:** Fixed-horizon frequentist math (chi-square SRM, two-proportion z-test, Welch-style RPV check). Does not replace sequential or Bayesian testing when peeking continuously before reaching planned sample size.

## Quick Start

```bash
# Install locally (optional, or run directly with python3 -m)
pip install -e .

# Plan required sample size
paywall-exp-gate plan --baseline 0.04 --mde 0.15 --alpha 0.05 --power 0.80 --format md

# Evaluate an experiment JSON file
paywall-exp-gate evaluate exp.json --format md --lang en
paywall-exp-gate evaluate exp.json --format junit
paywall-exp-gate evaluate exp.json --format json

# Start read-only stdio MCP server
paywall-exp-gate mcp
```

### Example Input (`exp.json`)

```json
{
  "name": "Annual Paywall Price Test ($29 vs $39)",
  "control_visitors": 20000,
  "variant_visitors": 20000,
  "control_conversions": 800,
  "variant_conversions": 760,
  "control_price": 29.0,
  "variant_price": 39.0,
  "monthly_visitors": 100000,
  "expected_split": 0.5,
  "control_refund_rate": 0.02,
  "variant_refund_rate": 0.021,
  "max_guardrail_regression_pp": 1.0,
  "alpha": 0.05,
  "power": 0.8,
  "mde_relative": 0.15
}
```

### Exit Codes

| Exit Code | Meaning |
| :--- | :--- |
| `0` | `SHIP`, or `HOLD` without SRM failure |
| `2` | `ROLL_BACK`, or SRM failure (`PEG101`) |
| `1` | Input validation, JSON parse, or file I/O error |

## MCP Tools (Read-Only, `2025-03-26`)

| Tool | Purpose |
| :--- | :--- |
| `evaluate_paywall_experiment` | Evaluate an `experiment_json` payload and return `SHIP` / `HOLD` / `ROLL_BACK` with `structuredContent` |
| `plan_experiment_sample_size` | Compute required sample size per arm and total visitors for target MDE, alpha, and power |

## Docker

```bash
docker build -t paywall-exp-gate .
docker run -i --rm paywall-exp-gate
```

## Development & Tests

```bash
python3 -W default -m unittest discover -s tests -v
```

## Links

- [Interactive Calculator](https://dengking-lab.github.io/paywall-exp-gate/)
- [OSS Radar](https://dengking-lab.github.io/oss-radar/)
- [prompt-bench-diff](https://dengking-lab.github.io/prompt-bench-diff/)
- [中文说明 (README.zh-CN.md)](README.zh-CN.md)

## License

MIT — Copyright (c) 2026 dengking-lab.
