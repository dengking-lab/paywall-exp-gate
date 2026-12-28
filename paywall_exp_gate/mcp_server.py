"""Read-only stdio JSON-RPC 2.0 MCP server for paywall-exp-gate."""

from __future__ import annotations

import json
import sys
from typing import Any

from . import __version__
from .core import evaluate_experiment, plan_sample_size

PROTOCOL_VERSION = "2025-03-26"

READ_ONLY_ANNOTATIONS = {
    "readOnlyHint": True,
    "destructiveHint": False,
    "idempotentHint": True,
    "openWorldHint": False,
}

TOOLS: list[dict[str, Any]] = [
    {
        "name": "evaluate_paywall_experiment",
        "title": "Evaluate Paywall Experiment",
        "description": (
            "Analyze a paywall or pricing A/B experiment JSON payload offline using fixed-horizon "
            "frequentist math (chi-square SRM check, two-proportion z-test, revenue-per-visitor "
            "delta, refund/churn guardrails, and sample-size power verification) to return SHIP, "
            "HOLD, or ROLL_BACK. Purely read-only computation with no network or file writes."
        ),
        "annotations": READ_ONLY_ANNOTATIONS,
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "required": ["experiment_json"],
            "properties": {
                "experiment_json": {
                    "type": "string",
                    "description": (
                        "JSON object string containing control_visitors, variant_visitors, "
                        "control_conversions, variant_conversions, control_price, variant_price, "
                        "monthly_visitors, and optional expected_split, alpha, power, mde_relative, "
                        "control_revenue, variant_revenue, control_refund_rate, variant_refund_rate, "
                        "control_churn_rate, variant_churn_rate, and max_guardrail_regression_pp."
                    ),
                },
                "lang": {
                    "type": "string",
                    "enum": ["en", "zh"],
                    "description": "Language code for summary text fields ('en' or 'zh'). Defaults to 'en'.",
                },
            },
        },
        "outputSchema": {
            "type": "object",
            "additionalProperties": False,
            "required": [
                "experiment",
                "decision",
                "exit_code",
                "summary",
                "srm",
                "conversion",
                "revenue",
                "power",
                "guardrails",
                "findings",
                "caveat",
            ],
            "properties": {
                "experiment": {"type": "string", "description": "Experiment display name."},
                "decision": {
                    "type": "string",
                    "enum": ["SHIP", "HOLD", "ROLL_BACK"],
                    "description": "Statistical gate decision verdict.",
                },
                "exit_code": {
                    "type": "integer",
                    "description": "CLI-equivalent exit code (2 for ROLL_BACK or SRM failure, else 0).",
                },
                "summary": {"type": "string", "description": "Human-readable rationale in the requested language."},
                "srm": {
                    "type": "object",
                    "description": "Sample Ratio Mismatch chi-square test metrics.",
                },
                "conversion": {
                    "type": "object",
                    "description": "Two-proportion z-test conversion metrics and 95% CI.",
                },
                "revenue": {
                    "type": "object",
                    "description": "Revenue-per-visitor delta and projected monthly/annual revenue impact.",
                },
                "power": {
                    "type": "object",
                    "description": "Fixed-horizon sample-size progress and underpowered flag.",
                },
                "guardrails": {
                    "type": "array",
                    "items": {"type": "object"},
                    "description": "Evaluated refund and churn guardrail checks.",
                },
                "findings": {
                    "type": "array",
                    "items": {"type": "object"},
                    "description": "Triggered rule codes (PEG101-PEG104) with severities and details.",
                },
                "caveat": {"type": "string", "description": "Honest statistical scope caveat."},
            },
        },
    },
    {
        "name": "plan_experiment_sample_size",
        "title": "Plan Experiment Sample Size",
        "description": (
            "Compute the required fixed-horizon visitors per arm and total traffic for a two-sided "
            "two-proportion conversion experiment given baseline conversion rate, relative minimum "
            "detectable effect, significance level, and power. Purely read-only computation with "
            "no network or file access."
        ),
        "annotations": READ_ONLY_ANNOTATIONS,
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "required": ["baseline_rate"],
            "properties": {
                "baseline_rate": {
                    "type": "number",
                    "description": "Control arm conversion rate as a decimal strictly between 0 and 1 (e.g. 0.04).",
                },
                "mde_relative": {
                    "type": "number",
                    "description": "Positive relative minimum detectable lift decimal (e.g. 0.15 for +15%). Defaults to 0.15.",
                },
                "alpha": {
                    "type": "number",
                    "description": "Two-sided Type I error rate strictly between 0 and 1. Defaults to 0.05.",
                },
                "power": {
                    "type": "number",
                    "description": "Target statistical power strictly between 0 and 1. Defaults to 0.80.",
                },
            },
        },
        "outputSchema": {
            "type": "object",
            "additionalProperties": False,
            "required": [
                "method",
                "baseline_rate",
                "target_variant_rate",
                "mde_relative",
                "mde_absolute_pp",
                "alpha",
                "power",
                "sample_size_per_arm",
                "total_sample_size",
                "caveat",
            ],
            "properties": {
                "method": {"type": "string", "description": "Statistical sizing formula identifier."},
                "baseline_rate": {"type": "number", "description": "Control baseline conversion rate."},
                "target_variant_rate": {"type": "number", "description": "Target variant conversion rate at MDE."},
                "mde_relative": {"type": "number", "description": "Relative minimum detectable effect."},
                "mde_absolute_pp": {"type": "number", "description": "Absolute lift in percentage points."},
                "alpha": {"type": "number", "description": "Two-sided significance threshold."},
                "power": {"type": "number", "description": "Target statistical power."},
                "sample_size_per_arm": {"type": "integer", "description": "Required visitors in each arm."},
                "total_sample_size": {"type": "integer", "description": "Required combined visitors across both arms."},
                "caveat": {"type": "string", "description": "Honest statistical scope caveat."},
            },
        },
    },
]


def _log(msg: str) -> None:
    sys.stderr.write(f"[paywall-exp-gate] {msg}\n")
    sys.stderr.flush()


def _send(payload: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _error_response(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def _handle_tool_call(params: dict[str, Any]) -> dict[str, Any]:
    name = params.get("name")
    args = params.get("arguments")
    if not isinstance(args, dict):
        args = {}

    if name == "evaluate_paywall_experiment":
        allowed = {"experiment_json", "lang"}
        extra = set(args.keys()) - allowed
        if extra:
            raise ValueError(f"Unexpected arguments: {', '.join(sorted(extra))}")
        exp_json = args.get("experiment_json")
        if not isinstance(exp_json, str):
            raise ValueError("Argument 'experiment_json' must be a JSON string.")
        lang = str(args.get("lang") or "en")
        if lang not in ("en", "zh"):
            raise ValueError("Argument 'lang' must be 'en' or 'zh'.")
        data = json.loads(exp_json)
        report = evaluate_experiment(data)
        structured = {
            "experiment": report["experiment"],
            "decision": report["decision"],
            "exit_code": report["exit_code"],
            "summary": report["reason_zh"] if lang == "zh" else report["reason_en"],
            "srm": report["srm"],
            "conversion": report["conversion"],
            "revenue": report["revenue"],
            "power": report["power"],
            "guardrails": report["guardrails"],
            "findings": report["findings"],
            "caveat": report["caveat_zh"] if lang == "zh" else report["caveat"],
        }
        return {
            "content": [{"type": "text", "text": json.dumps(structured, indent=2, ensure_ascii=False)}],
            "structuredContent": structured,
            "isError": False,
        }

    if name == "plan_experiment_sample_size":
        allowed = {"baseline_rate", "mde_relative", "alpha", "power"}
        extra = set(args.keys()) - allowed
        if extra:
            raise ValueError(f"Unexpected arguments: {', '.join(sorted(extra))}")
        if "baseline_rate" not in args:
            raise ValueError("Missing required argument 'baseline_rate'.")
        plan = plan_sample_size(
            baseline_rate=args["baseline_rate"],
            mde_relative=args.get("mde_relative", 0.15),
            alpha=args.get("alpha", 0.05),
            power=args.get("power", 0.80),
        )
        structured = {
            "method": plan["method"],
            "baseline_rate": plan["baseline_rate"],
            "target_variant_rate": plan["target_variant_rate"],
            "mde_relative": plan["mde_relative"],
            "mde_absolute_pp": plan["mde_absolute_pp"],
            "alpha": plan["alpha"],
            "power": plan["power"],
            "sample_size_per_arm": plan["sample_size_per_arm"],
            "total_sample_size": plan["total_sample_size"],
            "caveat": plan["caveat"],
        }
        return {
            "content": [{"type": "text", "text": json.dumps(structured, indent=2, ensure_ascii=False)}],
            "structuredContent": structured,
            "isError": False,
        }

    raise KeyError(f"Unknown tool: {name}")


def handle_message(msg: dict[str, Any]) -> dict[str, Any] | None:
    """Process one JSON-RPC 2.0 message and return a response dict (or None for notifications)."""
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
        return _error_response(msg.get("id") if isinstance(msg, dict) else None, -32600, "Invalid Request")

    method = msg.get("method")
    req_id = msg.get("id")
    has_id = "id" in msg

    if not isinstance(method, str):
        return _error_response(req_id, -32600, "Missing or invalid method") if has_id else None

    if not has_id:
        # Notification (e.g. notifications/initialized, notifications/cancelled)
        return None

    params = msg.get("params") or {}
    if not isinstance(params, dict):
        return _error_response(req_id, -32602, "Params must be an object")

    if method == "initialize":
        result = {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "paywall-exp-gate", "version": __version__},
        }
        return {"jsonrpc": "2.0", "id": req_id, "result": result}

    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}

    if method == "tools/call":
        try:
            call_result = _handle_tool_call(params)
        except KeyError as exc:
            return _error_response(req_id, -32602, str(exc))
        except (ValueError, json.JSONDecodeError) as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": f"Validation error: {exc}"}],
                    "isError": True,
                },
            }
        except Exception as exc:
            _log(f"Internal error in tools/call: {exc}")
            return _error_response(req_id, -32603, "Internal server error")
        return {"jsonrpc": "2.0", "id": req_id, "result": call_result}

    return _error_response(req_id, -32601, f"Method not found: {method}")


def run_stdio_server() -> int:
    """Run newline-delimited JSON-RPC 2.0 MCP server over stdio."""
    for line in sys.stdin:
        stripped = line.strip()
        if not stripped:
            continue
        try:
            msg = json.loads(stripped)
        except json.JSONDecodeError as exc:
            _send(_error_response(None, -32700, f"Parse error: {exc}"))
            continue
        resp = handle_message(msg)
        if resp is not None:
            _send(resp)
    return 0
