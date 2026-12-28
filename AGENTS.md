# AGENTS.md — paywall-exp-gate

Zero-dependency (Python 3.10+ stdlib only) frequentist paywall & pricing A/B experiment statistical decision gate (`SHIP` / `HOLD` / `ROLL_BACK`).

## Structure

- `paywall_exp_gate/core.py`: Pure `math` statistical engine (`plan_sample_size`, `evaluate_experiment`, `render_markdown`, `render_junit`).
- `paywall_exp_gate/cli.py`: CLI (`evaluate`, `plan`, `mcp`); exits `2` on `ROLL_BACK` or SRM failure (`PEG101`).
- `paywall_exp_gate/mcp_server.py`: Read-only stdio JSON-RPC 2.0 MCP server (`2025-03-26`, zero stdout noise).
- `skills/paywall-exp-gate/SKILL.md`: Concise offline Agent Skill.
- `site/index.html`: Zero-CDN bilingual (`EN | 中文`) interactive calculator using safe DOM APIs only.
- `tests/test_paywall_exp.py`: Unit tests covering decisions, math sanity, CLI, and MCP roundtrip.

## Conventions

- No third-party runtime dependencies in `pyproject.toml`.
- Keep all MCP server logs strictly on `stderr`; never print diagnostics to `stdout`.
- Avoid `innerHTML`, `outerHTML`, `document.write`, `eval`, and `new Function` in `site/index.html`.
- Run `python3 -W default -m unittest discover -s tests -v` before committing.
- Confirm with the user before pushing or creating any public GitHub repository.
