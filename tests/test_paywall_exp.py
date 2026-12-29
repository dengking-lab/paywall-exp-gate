"""Unit tests for paywall-exp-gate core math, CLI, and stdio MCP server."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

from paywall_exp_gate.core import (
    chi2_df1_p_value,
    evaluate_experiment,
    norm_ppf,
    plan_sample_size,
    render_junit,
    render_markdown,
    two_sided_p_from_z,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestStatMath(unittest.TestCase):
    def test_norm_ppf_critical_values(self) -> None:
        self.assertAlmostEqual(norm_ppf(0.975), 1.9599639845, places=6)
        self.assertAlmostEqual(norm_ppf(0.80), 0.8416212336, places=6)
        self.assertAlmostEqual(norm_ppf(0.95), 1.6448536269, places=6)
        self.assertAlmostEqual(norm_ppf(0.025), -1.9599639845, places=6)

    def test_p_values_and_srm(self) -> None:
        self.assertAlmostEqual(two_sided_p_from_z(1.9599639845), 0.05, places=5)
        self.assertAlmostEqual(chi2_df1_p_value(0.0), 1.0, places=6)
        self.assertAlmostEqual(chi2_df1_p_value(3.8414588), 0.05, places=4)
        self.assertLess(chi2_df1_p_value(10.8276), 0.001)

    def test_sample_size_sanity(self) -> None:
        plan = plan_sample_size(baseline_rate=0.04, mde_relative=0.15, alpha=0.05, power=0.80)
        # Standard two-proportion z-test yields ~17,943 visitors per arm.
        self.assertGreaterEqual(plan["sample_size_per_arm"], 17900)
        self.assertLessEqual(plan["sample_size_per_arm"], 18000)
        self.assertEqual(plan["total_sample_size"], plan["sample_size_per_arm"] * 2)
        self.assertIn("Fixed-horizon", plan["caveat"])

    def test_zero_alpha_rejected(self) -> None:
        with self.assertRaises(ValueError):
            evaluate_experiment(
                {
                    "control_visitors": 1000,
                    "variant_visitors": 1000,
                    "control_conversions": 40,
                    "variant_conversions": 50,
                    "control_price": 29.0,
                    "variant_price": 29.0,
                    "alpha": 0.0,
                }
            )


class TestDecisions(unittest.TestCase):
    def test_ship_winner_price_test(self) -> None:
        report = evaluate_experiment(
            {
                "name": "Annual Price $29 vs $39",
                "control_visitors": 20000,
                "variant_visitors": 20000,
                "control_conversions": 800,
                "variant_conversions": 760,
                "control_price": 29.0,
                "variant_price": 39.0,
                "monthly_visitors": 100000,
                "control_refund_rate": 0.02,
                "variant_refund_rate": 0.021,
            }
        )
        self.assertEqual(report["decision"], "SHIP")
        self.assertEqual(report["exit_code"], 0)
        self.assertEqual(report["srm"]["status"], "pass")
        self.assertFalse(report["power"]["underpowered"])
        self.assertGreater(report["revenue"]["rpv_delta"], 0.3)
        self.assertAlmostEqual(report["revenue"]["projected_monthly_impact"], 32200.0, places=2)
        self.assertEqual(report["findings"], [])
        md_en = render_markdown(report, lang="en")
        md_zh = render_markdown(report, lang="zh")
        self.assertIn("SHIP", md_en)
        self.assertIn("Fixed-horizon", md_en)
        self.assertIn("固定样本量", md_zh)

    def test_hold_srm_mismatch(self) -> None:
        report = evaluate_experiment(
            {
                "name": "Broken Split Test",
                "control_visitors": 20000,
                "variant_visitors": 18800,
                "control_conversions": 800,
                "variant_conversions": 880,
                "control_price": 29.0,
                "variant_price": 29.0,
                "expected_split": [50, 50],
            }
        )
        self.assertEqual(report["decision"], "HOLD")
        self.assertEqual(report["exit_code"], 2)
        self.assertEqual(report["srm"]["status"], "fail")
        codes = {f["code"] for f in report["findings"]}
        self.assertIn("PEG101", codes)

    def test_hold_underpowered_peeking(self) -> None:
        report = evaluate_experiment(
            {
                "name": "Early Peek",
                "control_visitors": 3000,
                "variant_visitors": 3000,
                "control_conversions": 120,
                "variant_conversions": 155,
                "control_price": 29.0,
                "variant_price": 29.0,
                "monthly_visitors": 50000,
            }
        )
        # Naive p < 0.05, yet underpowered check blocks premature SHIP.
        self.assertLess(report["conversion"]["p_value"], 0.05)
        self.assertTrue(report["power"]["underpowered"])
        self.assertEqual(report["decision"], "HOLD")
        self.assertEqual(report["exit_code"], 0)
        codes = {f["code"] for f in report["findings"]}
        self.assertIn("PEG104", codes)

    def test_roll_back_rpv_drop(self) -> None:
        report = evaluate_experiment(
            {
                "name": "Discount Trap",
                "control_visitors": 20000,
                "variant_visitors": 20000,
                "control_conversions": 800,
                "variant_conversions": 920,
                "control_price": 39.0,
                "variant_price": 25.0,
                "monthly_visitors": 100000,
            }
        )
        self.assertEqual(report["decision"], "ROLL_BACK")
        self.assertEqual(report["exit_code"], 2)
        self.assertLess(report["revenue"]["rpv_delta"], 0.0)
        codes = {f["code"] for f in report["findings"]}
        self.assertIn("PEG102", codes)

    def test_roll_back_refund_guardrail_spike(self) -> None:
        report = evaluate_experiment(
            {
                "name": "Refund Spike",
                "control_visitors": 20000,
                "variant_visitors": 20000,
                "control_conversions": 800,
                "variant_conversions": 960,
                "control_price": 29.0,
                "variant_price": 29.0,
                "control_refund_rate": 0.02,
                "variant_refund_rate": 0.048,
                "max_guardrail_regression_pp": 1.0,
            }
        )
        self.assertEqual(report["decision"], "ROLL_BACK")
        self.assertEqual(report["exit_code"], 2)
        codes = {f["code"] for f in report["findings"]}
        self.assertIn("PEG103", codes)

    def test_hold_mild_guardrail_breach(self) -> None:
        report = evaluate_experiment(
            {
                "name": "Mild Refund Bump",
                "control_visitors": 20000,
                "variant_visitors": 20000,
                "control_conversions": 800,
                "variant_conversions": 960,
                "control_price": 29.0,
                "variant_price": 29.0,
                "control_refund_rate": 0.02,
                "variant_refund_rate": 0.032,
                "max_guardrail_regression_pp": 1.0,
            }
        )
        self.assertEqual(report["decision"], "HOLD")
        self.assertEqual(report["exit_code"], 0)
        codes = {f["code"] for f in report["findings"]}
        self.assertIn("PEG103", codes)


class TestCLIAndMCP(unittest.TestCase):
    def test_cli_exit_code_2_and_junit(self) -> None:
        payload = {
            "name": "CLI Rollback Fixture",
            "control_visitors": 20000,
            "variant_visitors": 20000,
            "control_conversions": 800,
            "variant_conversions": 920,
            "control_price": 39.0,
            "variant_price": 25.0,
            "monthly_visitors": 100000,
        }
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tmp:
            json.dump(payload, tmp)
            tmp_path = Path(tmp.name)
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "paywall_exp_gate", "evaluate", str(tmp_path), "--format", "junit"],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 2)
            self.assertEqual(proc.stderr, "")
            root = ET.fromstring(proc.stdout)
            self.assertEqual(root.tag, "testsuite")
            self.assertEqual(root.attrib["failures"], "1")
            self.assertIn("PEG102", proc.stdout)

            plan_proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "paywall_exp_gate",
                    "plan",
                    "--baseline",
                    "0.04",
                    "--mde",
                    "0.15",
                    "--format",
                    "json",
                ],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(plan_proc.returncode, 0)
            plan_data = json.loads(plan_proc.stdout)
            self.assertGreaterEqual(plan_data["sample_size_per_arm"], 17900)
        finally:
            tmp_path.unlink(missing_ok=True)

    def test_mcp_stdio_roundtrip_and_structured_content(self) -> None:
        exp_payload = json.dumps(
            {
                "name": "MCP Price Win",
                "control_visitors": 20000,
                "variant_visitors": 20000,
                "control_conversions": 800,
                "variant_conversions": 760,
                "control_price": 29.0,
                "variant_price": 39.0,
                "monthly_visitors": 100000,
            }
        )
        requests = [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "test", "version": "0.1"}},
            },
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "evaluate_paywall_experiment",
                    "arguments": {"experiment_json": exp_payload, "lang": "en"},
                },
            },
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "plan_experiment_sample_size",
                    "arguments": {"baseline_rate": 0.04, "mde_relative": 0.15},
                },
            },
        ]
        stdin_data = "\n".join(json.dumps(r) for r in requests) + "\n"
        proc = subprocess.run(
            [sys.executable, "-m", "paywall_exp_gate", "mcp"],
            cwd=str(REPO_ROOT),
            input=stdin_data,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(proc.stderr, "")
        lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
        self.assertEqual(len(lines), 4)

        init_resp, list_resp, eval_resp, plan_resp = (json.loads(ln) for ln in lines)
        self.assertEqual(init_resp["result"]["protocolVersion"], "2025-03-26")

        tools = list_resp["result"]["tools"]
        self.assertEqual(len(tools), 2)
        for tool in tools:
            self.assertIn("title", tool)
            self.assertIn("outputSchema", tool)
            self.assertTrue(tool["annotations"]["readOnlyHint"])
            self.assertFalse(tool["annotations"]["destructiveHint"])
            self.assertFalse(tool["inputSchema"]["additionalProperties"])

        eval_res = eval_resp["result"]
        self.assertFalse(eval_res["isError"])
        self.assertEqual(eval_res["structuredContent"]["decision"], "SHIP")
        self.assertEqual(json.loads(eval_res["content"][0]["text"]), eval_res["structuredContent"])

        plan_res = plan_resp["result"]
        self.assertFalse(plan_res["isError"])
        self.assertGreaterEqual(plan_res["structuredContent"]["sample_size_per_arm"], 17900)
        self.assertEqual(json.loads(plan_res["content"][0]["text"]), plan_res["structuredContent"])

    def test_render_junit_helper(self) -> None:
        report = evaluate_experiment(
            {
                "name": "JUnit Hold",
                "control_visitors": 2000,
                "variant_visitors": 2000,
                "control_conversions": 80,
                "variant_conversions": 90,
                "control_price": 20.0,
                "variant_price": 20.0,
            }
        )
        xml_text = render_junit(report)
        root = ET.fromstring(xml_text)
        self.assertEqual(root.attrib["tests"], "4")
        self.assertEqual(root.attrib["failures"], "0")
        self.assertEqual(root.attrib["skipped"], "1")

    def test_unequal_split_scales_power_requirements(self) -> None:
        report = evaluate_experiment(
            {
                "control_visitors": 18000,
                "control_conversions": 720,
                "variant_visitors": 72000,
                "variant_conversions": 2736,
                "control_price": 29.0,
                "variant_price": 39.0,
                "expected_split": [0.2, 0.8],
            }
        )
        pwr = report["power"]
        self.assertGreater(pwr["required_total"], pwr["required_per_arm"] * 2)
        self.assertLess(pwr["required_control"], pwr["required_variant"])
        self.assertEqual(pwr["required_control"] + pwr["required_variant"], pwr["required_total"])


if __name__ == "__main__":
    unittest.main()
