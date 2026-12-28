"""Command-line interface for paywall-exp-gate."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Sequence

from . import __version__
from .core import evaluate_experiment, plan_sample_size, render_junit, render_markdown
from .mcp_server import run_stdio_server


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="paywall-exp-gate",
        description="Zero-dependency frequentist paywall & pricing A/B experiment decision gate.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    ev = sub.add_parser("evaluate", help="Evaluate an experiment JSON file.")
    ev.add_argument("experiment_file", help="Path to experiment JSON file, or '-' for stdin.")
    ev.add_argument(
        "--format",
        choices=("md", "json", "junit"),
        default="md",
        dest="output_format",
        help="Output format (default: md).",
    )
    ev.add_argument(
        "--lang",
        choices=("en", "zh"),
        default="en",
        help="Output language for Markdown reports (default: en).",
    )

    pl = sub.add_parser("plan", help="Plan required per-arm sample size.")
    pl.add_argument("--baseline", type=float, required=True, help="Baseline conversion rate (0..1).")
    pl.add_argument(
        "--mde",
        type=float,
        default=0.15,
        help="Target relative minimum detectable effect (default: 0.15).",
    )
    pl.add_argument("--alpha", type=float, default=0.05, help="Two-sided alpha (default: 0.05).")
    pl.add_argument("--power", type=float, default=0.80, help="Statistical power (default: 0.80).")
    pl.add_argument(
        "--format",
        choices=("md", "json"),
        default="md",
        dest="output_format",
        help="Output format (default: md).",
    )
    pl.add_argument(
        "--lang",
        choices=("en", "zh"),
        default="en",
        help="Output language for Markdown reports (default: en).",
    )

    sub.add_parser("mcp", help="Run the read-only stdio JSON-RPC 2.0 MCP server.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "mcp":
        return run_stdio_server()

    if args.command == "plan":
        try:
            plan = plan_sample_size(
                baseline_rate=args.baseline,
                mde_relative=args.mde,
                alpha=args.alpha,
                power=args.power,
            )
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        if args.output_format == "json":
            print(json.dumps(plan, indent=2, ensure_ascii=False))
        else:
            print(render_markdown(plan, lang=args.lang), end="")
        return 0

    if args.command == "evaluate":
        try:
            if args.experiment_file == "-":
                raw = sys.stdin.read()
            else:
                raw = Path(args.experiment_file).read_text(encoding="utf-8")
            payload = json.loads(raw)
            report = evaluate_experiment(payload)
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

        if args.output_format == "json":
            print(json.dumps(report, indent=2, ensure_ascii=False))
        elif args.output_format == "junit":
            print(render_junit(report), end="")
        else:
            print(render_markdown(report, lang=args.lang), end="")

        return int(report["exit_code"])

    return 1
