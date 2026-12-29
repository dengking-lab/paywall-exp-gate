"""Pure-Python frequentist statistical decision engine for paywall/pricing A/B tests."""

from __future__ import annotations

import math
from typing import Any
import xml.etree.ElementTree as ET

CAVEAT_EN = (
    "Fixed-horizon frequentist math (chi-square SRM, two-proportion z-test, "
    "Welch-style RPV check). Does not replace sequential or Bayesian testing "
    "when peeking continuously before reaching planned sample size."
)
CAVEAT_ZH = (
    "说明：采用固定样本量频率学派统计检验（卡方 SRM、双比例 z 检验、"
    "Welch 风格 RPV 近似检验）。若在达到计划样本量前持续偷看结果，"
    "本工具不替代序贯检验或贝叶斯检验。"
)


def norm_cdf(z: float) -> float:
    """Standard normal cumulative distribution function."""
    return 0.5 * math.erfc(-z / math.sqrt(2.0))


def two_sided_p_from_z(z: float) -> float:
    """Exact two-sided normal p-value using complementary error function."""
    return math.erfc(abs(z) / math.sqrt(2.0))


def chi2_df1_p_value(chi2: float) -> float:
    """Exact upper-tail p-value for chi-square distribution with 1 degree of freedom."""
    if chi2 <= 0.0:
        return 1.0
    return math.erfc(math.sqrt(chi2 / 2.0))


def norm_ppf(p: float) -> float:
    """Inverse standard normal CDF (Peter J. Acklam rational approximation)."""
    if not (0.0 < p < 1.0):
        raise ValueError(f"Probability must be strictly between 0 and 1, got {p!r}.")

    a = (
        -3.969683028665376e01,
        2.209460984245205e02,
        -2.759285104469687e02,
        1.383577518672690e02,
        -3.066479806614716e01,
        2.506628277459239e00,
    )
    b = (
        -5.447609879822406e01,
        1.615858368580409e02,
        -1.556989798598866e02,
        6.680131188771972e01,
        -1.328068155288572e01,
    )
    c = (
        -7.784894002430293e-03,
        -3.223964580411365e-01,
        -2.400758277161838e00,
        -2.549732539343734e00,
        4.374664141464968e00,
        2.938163982698783e00,
    )
    d = (
        7.784695709041462e-03,
        3.224671290700398e-01,
        2.445134137142996e00,
        3.754408661907416e00,
    )

    p_low = 0.02425
    p_high = 1.0 - p_low

    if p < p_low:
        q = math.sqrt(-2.0 * math.log(p))
        num = ((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]
        den = (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0
        return num / den
    if p <= p_high:
        q = p - 0.5
        r = q * q
        num = (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q
        den = ((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0
        return num / den

    q = math.sqrt(-2.0 * math.log(1.0 - p))
    num = ((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]
    den = (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0
    return -(num / den)


def _require_int(data: dict[str, Any], key: str, minimum: int = 0) -> int:
    if key not in data or data[key] is None:
        raise ValueError(f"Missing required field '{key}'.")
    val = data[key]
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ValueError(f"Field '{key}' must be an integer, got {val!r}.")
    if isinstance(val, float) and not val.is_integer():
        raise ValueError(f"Field '{key}' must be a whole number, got {val!r}.")
    iv = int(val)
    if iv < minimum:
        raise ValueError(f"Field '{key}' must be >= {minimum}, got {iv}.")
    return iv


def _optional_float(data: dict[str, Any], key: str, default: float | None = None) -> float | None:
    if key not in data or data[key] is None:
        return default
    val = data[key]
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ValueError(f"Field '{key}' must be numeric, got {val!r}.")
    fv = float(val)
    if not math.isfinite(fv):
        raise ValueError(f"Field '{key}' must be finite, got {val!r}.")
    return fv


def _parse_expected_split(raw: Any) -> float:
    """Return expected control traffic proportion in (0, 1)."""
    if raw is None:
        return 0.5
    if isinstance(raw, (list, tuple)):
        if len(raw) != 2:
            raise ValueError("Field 'expected_split' list must have exactly 2 values.")
        if any(isinstance(x, bool) or not isinstance(x, (int, float)) for x in raw):
            raise ValueError("Field 'expected_split' list entries must be numeric.")
        c_val, v_val = float(raw[0]), float(raw[1])
        if c_val <= 0.0 or v_val <= 0.0 or not math.isfinite(c_val + v_val):
            raise ValueError("Field 'expected_split' values must be positive finite numbers.")
        return c_val / (c_val + v_val)
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        raise ValueError(f"Field 'expected_split' must be a float or 2-item list, got {raw!r}.")
    split = float(raw)
    if not (0.0 < split < 1.0):
        raise ValueError(f"Field 'expected_split' must be between 0 and 1, got {split}.")
    return split


def _validate_probability(value: float, name: str, allow_edges: bool = False) -> float:
    if not math.isfinite(value):
        raise ValueError(f"Field '{name}' must be finite.")
    if allow_edges:
        if not (0.0 <= value <= 1.0):
            raise ValueError(f"Field '{name}' must be between 0 and 1, got {value}.")
    else:
        if not (0.0 < value < 1.0):
            raise ValueError(f"Field '{name}' must be strictly between 0 and 1, got {value}.")
    return value


def plan_sample_size(
    baseline_rate: float,
    mde_relative: float = 0.15,
    alpha: float = 0.05,
    power: float = 0.80,
) -> dict[str, Any]:
    """Calculate required per-arm sample size for a two-sided two-proportion z-test."""
    if isinstance(baseline_rate, bool) or not isinstance(baseline_rate, (int, float)):
        raise ValueError("baseline_rate must be numeric.")
    if isinstance(mde_relative, bool) or not isinstance(mde_relative, (int, float)):
        raise ValueError("mde_relative must be numeric.")
    if isinstance(alpha, bool) or not isinstance(alpha, (int, float)):
        raise ValueError("alpha must be numeric.")
    if isinstance(power, bool) or not isinstance(power, (int, float)):
        raise ValueError("power must be numeric.")

    p1 = _validate_probability(float(baseline_rate), "baseline_rate")
    mde = float(mde_relative)
    if not math.isfinite(mde) or mde <= 0.0:
        raise ValueError(f"mde_relative must be > 0, got {mde_relative!r}.")
    alpha_f = _validate_probability(float(alpha), "alpha")
    power_f = _validate_probability(float(power), "power")

    p2 = p1 * (1.0 + mde)
    if p2 >= 1.0:
        raise ValueError(
            f"Target variant rate baseline_rate * (1 + mde_relative) = {p2:.6f} must be < 1.0."
        )

    delta = abs(p2 - p1)
    p_bar = 0.5 * (p1 + p2)
    z_alpha = norm_ppf(1.0 - alpha_f / 2.0)
    z_beta = norm_ppf(power_f)

    term_h0 = z_alpha * math.sqrt(2.0 * p_bar * (1.0 - p_bar))
    term_h1 = z_beta * math.sqrt(p1 * (1.0 - p1) + p2 * (1.0 - p2))
    sample_per_arm = math.ceil(((term_h0 + term_h1) ** 2) / (delta ** 2))

    return {
        "method": "two_proportion_z_test_fixed_horizon",
        "baseline_rate": round(p1, 6),
        "target_variant_rate": round(p2, 6),
        "mde_relative": round(mde, 6),
        "mde_absolute_pp": round((p2 - p1) * 100.0, 4),
        "alpha": round(alpha_f, 6),
        "power": round(power_f, 6),
        "z_alpha": round(z_alpha, 6),
        "z_beta": round(z_beta, 6),
        "sample_size_per_arm": int(sample_per_arm),
        "total_sample_size": int(sample_per_arm * 2),
        "caveat": CAVEAT_EN,
        "caveat_zh": CAVEAT_ZH,
    }


def _evaluate_guardrail(
    metric: str,
    label_en: str,
    label_zh: str,
    control_rate: float | None,
    variant_rate: float | None,
    max_regression_pp: float,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None, bool, bool]:
    """Check one guardrail rate pair; returns (summary, finding, is_severe, is_breach)."""
    if control_rate is None and variant_rate is None:
        return None, None, False, False
    if control_rate is None or variant_rate is None:
        raise ValueError(
            f"Both 'control_{metric}' and 'variant_{metric}' must be provided together."
        )
    c = _validate_probability(control_rate, f"control_{metric}", allow_edges=True)
    v = _validate_probability(variant_rate, f"variant_{metric}", allow_edges=True)
    delta_pp = (v - c) * 100.0
    breached = delta_pp > max_regression_pp
    severe = delta_pp >= max_regression_pp * 1.5

    summary = {
        "metric": metric,
        "control_rate": round(c, 6),
        "variant_rate": round(v, 6),
        "delta_pp": round(delta_pp, 4),
        "max_regression_pp": round(max_regression_pp, 4),
        "status": "fail" if breached else "pass",
        "severity_tier": "severe" if severe else ("warn" if breached else "clean"),
    }
    if not breached:
        return summary, None, False, False

    action_en = "ROLL_BACK" if severe else "HOLD"
    action_zh = "回滚 (ROLL_BACK)" if severe else "暂缓 (HOLD)"
    finding = {
        "code": "PEG103",
        "severity": "high",
        "metric": metric,
        "title_en": f"Guardrail breach: {label_en} increased by {delta_pp:+.2f} pp",
        "title_zh": f"护栏告警：{label_zh}上升 {delta_pp:+.2f} 个百分点",
        "detail_en": (
            f"{label_en} moved from {c * 100.0:.2f}% to {v * 100.0:.2f}% "
            f"(+{delta_pp:.2f} pp, threshold +{max_regression_pp:.2f} pp); "
            f"recommend {action_en}."
        ),
        "detail_zh": (
            f"{label_zh}从 {c * 100.0:.2f}% 升至 {v * 100.0:.2f}% "
            f"(+{delta_pp:.2f} pp，阈值 +{max_regression_pp:.2f} pp)；"
            f"建议{action_zh}。"
        ),
    }
    return summary, finding, severe, True


def evaluate_experiment(data: dict[str, Any]) -> dict[str, Any]:
    """Evaluate a paywall/pricing A/B experiment and return SHIP, HOLD, or ROLL_BACK."""
    if not isinstance(data, dict):
        raise ValueError("Experiment input must be a JSON object.")

    name = str(data.get("name") or "Paywall Experiment")
    n_c = _require_int(data, "control_visitors", minimum=1)
    n_v = _require_int(data, "variant_visitors", minimum=1)
    conv_c = _require_int(data, "control_conversions", minimum=0)
    conv_v = _require_int(data, "variant_conversions", minimum=0)

    if conv_c > n_c:
        raise ValueError(f"control_conversions ({conv_c}) cannot exceed control_visitors ({n_c}).")
    if conv_v > n_v:
        raise ValueError(f"variant_conversions ({conv_v}) cannot exceed variant_visitors ({n_v}).")

    price_c = _optional_float(data, "control_price", default=0.0)
    price_v = _optional_float(data, "variant_price", default=price_c)
    assert price_c is not None and price_v is not None
    if price_c < 0.0 or price_v < 0.0:
        raise ValueError("Prices must be non-negative.")

    monthly_visitors = _optional_float(data, "monthly_visitors", default=float(n_c + n_v))
    assert monthly_visitors is not None
    if monthly_visitors < 0.0:
        raise ValueError("monthly_visitors must be non-negative.")

    split_c = _parse_expected_split(data.get("expected_split", data.get("expected_control_ratio")))
    split_v = 1.0 - split_c

    alpha_opt = _optional_float(data, "alpha", default=0.05)
    alpha = _validate_probability(0.05 if alpha_opt is None else alpha_opt, "alpha")
    power_opt = _optional_float(data, "power", default=0.80)
    power = _validate_probability(0.80 if power_opt is None else power_opt, "power")
    mde_opt = _optional_float(data, "mde_relative", default=0.15)
    mde_relative = 0.15 if mde_opt is None else mde_opt
    if mde_relative <= 0.0:
        raise ValueError(f"mde_relative must be > 0, got {mde_relative}.")
    srm_alpha_opt = _optional_float(data, "srm_alpha", default=0.001)
    srm_alpha = _validate_probability(0.001 if srm_alpha_opt is None else srm_alpha_opt, "srm_alpha")
    guardrail_opt = _optional_float(data, "max_guardrail_regression_pp", default=1.0)
    max_guardrail_pp = 1.0 if guardrail_opt is None else guardrail_opt
    if max_guardrail_pp < 0.0:
        raise ValueError(f"max_guardrail_regression_pp must be >= 0, got {max_guardrail_pp}.")

    rev_c_opt = _optional_float(data, "control_revenue", default=None)
    rev_v_opt = _optional_float(data, "variant_revenue", default=None)
    if (rev_c_opt is None) != (rev_v_opt is None):
        raise ValueError("Both 'control_revenue' and 'variant_revenue' must be provided together.")
    if rev_c_opt is not None and rev_c_opt < 0.0:
        raise ValueError("control_revenue must be non-negative.")
    if rev_v_opt is not None and rev_v_opt < 0.0:
        raise ValueError("variant_revenue must be non-negative.")

    rpv_std_c_opt = _optional_float(data, "control_rpv_std", default=None)
    rpv_std_v_opt = _optional_float(data, "variant_rpv_std", default=None)
    if (rpv_std_c_opt is None) != (rpv_std_v_opt is None):
        raise ValueError("Both 'control_rpv_std' and 'variant_rpv_std' must be provided together.")
    if rpv_std_c_opt is not None and rpv_std_c_opt < 0.0:
        raise ValueError("control_rpv_std must be non-negative.")
    if rpv_std_v_opt is not None and rpv_std_v_opt < 0.0:
        raise ValueError("variant_rpv_std must be non-negative.")

    findings: list[dict[str, Any]] = []

    # 1. Sample Ratio Mismatch (SRM)
    total_n = n_c + n_v
    expected_c = total_n * split_c
    expected_v = total_n * split_v
    srm_chi2 = ((n_c - expected_c) ** 2) / expected_c + ((n_v - expected_v) ** 2) / expected_v
    srm_p = chi2_df1_p_value(srm_chi2)
    srm_failed = srm_p < srm_alpha

    if srm_failed:
        findings.append(
            {
                "code": "PEG101",
                "severity": "high",
                "metric": "srm",
                "title_en": f"Sample Ratio Mismatch detected (p={srm_p:.2e})",
                "title_zh": f"检测到样本比例失衡 SRM (p={srm_p:.2e})",
                "detail_en": (
                    f"Observed split {n_c:,} / {n_v:,} ({n_c / total_n * 100.0:.2f}% / "
                    f"{n_v / total_n * 100.0:.2f}%) differs from expected "
                    f"{split_c * 100.0:.1f}% / {split_v * 100.0:.1f}% "
                    f"(chi2={srm_chi2:.2f}, p={srm_p:.2e} < {srm_alpha})."
                ),
                "detail_zh": (
                    f"观测分流 {n_c:,} / {n_v:,} ({n_c / total_n * 100.0:.2f}% / "
                    f"{n_v / total_n * 100.0:.2f}%) 偏离预期 "
                    f"{split_c * 100.0:.1f}% / {split_v * 100.0:.1f}% "
                    f"(chi2={srm_chi2:.2f}, p={srm_p:.2e} < {srm_alpha})。"
                ),
            }
        )

    # 2. Two-proportion z-test (conversion)
    cr_c = conv_c / n_c
    cr_v = conv_v / n_v
    abs_lift = cr_v - cr_c
    rel_lift = (abs_lift / cr_c) if cr_c > 0.0 else None

    p_pool = (conv_c + conv_v) / total_n
    se_pool = math.sqrt(max(0.0, p_pool * (1.0 - p_pool) * (1.0 / n_c + 1.0 / n_v)))
    z_conv = (abs_lift / se_pool) if se_pool > 0.0 else 0.0
    p_conv = two_sided_p_from_z(z_conv) if se_pool > 0.0 else (1.0 if abs_lift == 0.0 else 0.0)

    z_95 = norm_ppf(0.975)
    se_unpooled = math.sqrt(
        max(0.0, (cr_c * (1.0 - cr_c)) / n_c + (cr_v * (1.0 - cr_v)) / n_v)
    )
    ci95_low = abs_lift - z_95 * se_unpooled
    ci95_high = abs_lift + z_95 * se_unpooled

    # 3. Revenue-per-visitor (RPV) & projected monthly revenue impact
    if rev_c_opt is not None and rev_v_opt is not None:
        rev_c = rev_c_opt
        rev_v = rev_v_opt
        eff_price_c = (rev_c / conv_c) if conv_c > 0 else price_c
        eff_price_v = (rev_v / conv_v) if conv_v > 0 else price_v
        rpv_mode = "observed_revenue_std" if rpv_std_c_opt is not None else "bernoulli_arpu_approx"
    else:
        rev_c = conv_c * price_c
        rev_v = conv_v * price_v
        eff_price_c = price_c
        eff_price_v = price_v
        rpv_mode = "observed_revenue_std" if rpv_std_c_opt is not None else "exact_binary_price"

    rpv_c = rev_c / n_c
    rpv_v = rev_v / n_v
    rpv_delta = rpv_v - rpv_c
    rpv_rel_lift = (rpv_delta / rpv_c) if rpv_c > 0.0 else None
    monthly_impact = rpv_delta * monthly_visitors
    annual_impact = monthly_impact * 12.0

    use_conversion_fallback = price_c == 0.0 and price_v == 0.0 and rev_c == 0.0 and rev_v == 0.0

    if rpv_std_c_opt is not None and rpv_std_v_opt is not None:
        var_c_over_n = (rpv_std_c_opt ** 2) / n_c
        var_v_over_n = (rpv_std_v_opt ** 2) / n_v
    else:
        var_c_over_n = ((eff_price_c ** 2) * cr_c * (1.0 - cr_c)) / n_c
        var_v_over_n = ((eff_price_v ** 2) * cr_v * (1.0 - cr_v)) / n_v

    se_rpv = math.sqrt(max(0.0, var_c_over_n + var_v_over_n))
    z_rpv = (rpv_delta / se_rpv) if se_rpv > 0.0 else 0.0
    p_rpv = two_sided_p_from_z(z_rpv) if se_rpv > 0.0 else (1.0 if rpv_delta == 0.0 else 0.0)
    rpv_ci95_low = rpv_delta - z_95 * se_rpv
    rpv_ci95_high = rpv_delta + z_95 * se_rpv

    if use_conversion_fallback:
        primary_delta = abs_lift
        primary_p = p_conv
    else:
        primary_delta = rpv_delta
        primary_p = p_rpv

    significant_rpv_drop = primary_delta < 0.0 and primary_p < alpha
    if significant_rpv_drop:
        if use_conversion_fallback:
            detail_en = (
                f"Conversion dropped from {cr_c * 100.0:.2f}% to {cr_v * 100.0:.2f}% "
                f"(p={primary_p:.4g} < {alpha})."
            )
            detail_zh = (
                f"转化率从 {cr_c * 100.0:.2f}% 降至 {cr_v * 100.0:.2f}% "
                f"(p={primary_p:.4g} < {alpha})。"
            )
        else:
            detail_en = (
                f"RPV dropped from ${rpv_c:.4f} to ${rpv_v:.4f} "
                f"({rpv_delta:+.4f}/visitor, p={p_rpv:.4g} < {alpha}), "
                f"projected {monthly_impact:+,.0f}/month impact."
            )
            detail_zh = (
                f"单访客收入 RPV 从 ${rpv_c:.4f} 降至 ${rpv_v:.4f} "
                f"({rpv_delta:+.4f}/访客，p={p_rpv:.4g} < {alpha})，"
                f"预计月度影响 {monthly_impact:+,.0f}。"
            )
        findings.append(
            {
                "code": "PEG102",
                "severity": "high",
                "metric": "conversion" if use_conversion_fallback else "rpv",
                "title_en": "Statistically significant revenue-per-visitor drop",
                "title_zh": "单访客收入 (RPV) 显著下降",
                "detail_en": detail_en,
                "detail_zh": detail_zh,
            }
        )

    # 4. Guardrails (refund_rate, churn_rate)
    guardrails: list[dict[str, Any]] = []
    any_guardrail_breach = False
    severe_guardrail_breach = False

    refund_c = _optional_float(data, "control_refund_rate", default=None)
    refund_v = _optional_float(data, "variant_refund_rate", default=None)
    r_sum, r_find, r_sev, r_breach = _evaluate_guardrail(
        "refund_rate", "Refund rate", "退款率", refund_c, refund_v, max_guardrail_pp
    )
    if r_sum is not None:
        guardrails.append(r_sum)
    if r_find is not None:
        findings.append(r_find)
    any_guardrail_breach = any_guardrail_breach or r_breach
    severe_guardrail_breach = severe_guardrail_breach or r_sev

    churn_c = _optional_float(data, "control_churn_rate", default=None)
    churn_v = _optional_float(data, "variant_churn_rate", default=None)
    c_sum, c_find, c_sev, c_breach = _evaluate_guardrail(
        "churn_rate", "Churn rate", "流失率", churn_c, churn_v, max_guardrail_pp
    )
    if c_sum is not None:
        guardrails.append(c_sum)
    if c_find is not None:
        findings.append(c_find)
    any_guardrail_breach = any_guardrail_breach or c_breach
    severe_guardrail_breach = severe_guardrail_breach or c_sev

    # Net-of-refund RPV informational metric
    net_rpv_c = (rpv_c * (1.0 - refund_c)) if refund_c is not None else None
    net_rpv_v = (rpv_v * (1.0 - refund_v)) if refund_v is not None else None
    net_rpv_delta = (net_rpv_v - net_rpv_c) if (net_rpv_c is not None and net_rpv_v is not None) else None

    # 5. Peeking / underpowered check (adjusted for unequal expected_split allocation)
    baseline_for_plan = cr_c if (0.0 < cr_c < 1.0) else None
    underpowered = False
    required_control = 0
    required_variant = 0
    required_total = 0
    if baseline_for_plan is not None and baseline_for_plan * (1.0 + mde_relative) < 1.0:
        plan = plan_sample_size(
            baseline_rate=baseline_for_plan,
            mde_relative=mde_relative,
            alpha=alpha,
            power=power,
        )
        equal_per_arm = plan["sample_size_per_arm"]
        if abs(split_c - 0.5) < 1e-9:
            required_control = equal_per_arm
            required_variant = equal_per_arm
            required_total = equal_per_arm * 2
            required_per_arm = equal_per_arm
        else:
            alloc_scale = 1.0 / (4.0 * split_c * split_v)
            scaled_total = int(math.ceil(2.0 * equal_per_arm * alloc_scale))
            required_control = int(math.ceil(scaled_total * split_c))
            required_variant = int(math.ceil(scaled_total * split_v))
            required_total = required_control + required_variant
            required_per_arm = equal_per_arm
        min_arm_n = min(n_c, n_v)
        progress_c = (n_c / required_control) if required_control > 0 else 1.0
        progress_v = (n_v / required_variant) if required_variant > 0 else 1.0
        progress_ratio = min(1.0, min(progress_c, progress_v))
        underpowered = (n_c < required_control) or (n_v < required_variant)
        remaining_per_arm = max(0, required_control - n_c, required_variant - n_v)
    else:
        required_per_arm = 0
        min_arm_n = min(n_c, n_v)
        progress_ratio = 0.0
        underpowered = True
        remaining_per_arm = 0

    if underpowered:
        findings.append(
            {
                "code": "PEG104",
                "severity": "medium",
                "metric": "power",
                "title_en": (
                    f"Underpowered sample (C {n_c:,}/{required_control:,}, V {n_v:,}/{required_variant:,})"
                    if required_total > 0
                    else "Unable to compute required power sample from extreme baseline rate"
                ),
                "title_zh": (
                    f"样本量不足 (对照 {n_c:,}/{required_control:,}, 实验 {n_v:,}/{required_variant:,})"
                    if required_total > 0
                    else "基准转化率为极端值，无法计算所需样本量"
                ),
                "detail_en": (
                    f"Observed arms (control={n_c:,}, variant={n_v:,}) are below required allocation "
                    f"(control={required_control:,}, variant={required_variant:,}, split={split_c:.0%}/{split_v:.0%}) "
                    f"for {mde_relative * 100.0:.1f}% relative MDE (alpha={alpha}, power={power}). Avoid premature SHIP decisions."
                ),
                "detail_zh": (
                    f"当前样本 (对照={n_c:,}, 实验={n_v:,}) 低于按 {split_c:.0%}/{split_v:.0%} 分流所需的固定样本量 "
                    f"(对照={required_control:,}, 实验={required_variant:,})，目标相对 MDE {mde_relative * 100.0:.1f}% "
                    f"(alpha={alpha}, power={power})。请勿提前上线。"
                ),
            }
        )

    # 6. Decision matrix
    if srm_failed:
        decision = "HOLD"
        reason_en = "SRM failure invalidates traffic randomization; fix split instrumentation before trusting lift."
        reason_zh = "样本比例失衡 (SRM) 破坏随机分流可靠性；请先排查分流埋点，再解读实验收益。"
    elif significant_rpv_drop or severe_guardrail_breach:
        decision = "ROLL_BACK"
        if significant_rpv_drop and severe_guardrail_breach:
            reason_en = "Significant RPV drop and severe guardrail regression detected; roll back immediately."
            reason_zh = "同时检测到 RPV 显著下降与严重护栏回退；建议立即回滚。"
        elif significant_rpv_drop:
            reason_en = "Statistically significant drop in RPV (or conversion); roll back variant."
            reason_zh = "单访客收入 (RPV) 或转化率显著下降；建议回滚实验组。"
        else:
            reason_en = "Severe refund/churn guardrail breach exceeds safety limit; roll back variant."
            reason_zh = "退款率或流失率护栏严重恶化，超出安全阈值；建议回滚实验组。"
    elif any_guardrail_breach:
        decision = "HOLD"
        reason_en = "Guardrail metric regressed past configured threshold; hold and investigate before shipping."
        reason_zh = "护栏指标超过设定回退阈值；请先暂缓并排查原因。"
    elif underpowered:
        decision = "HOLD"
        reason_en = "Experiment has not reached planned fixed-horizon sample size; hold to avoid peeking bias."
        reason_zh = "实验尚未达到计划的固定样本量；请继续收集数据以避免偷看偏差。"
    elif primary_delta > 0.0 and primary_p < alpha:
        decision = "SHIP"
        reason_en = "No SRM, adequately powered, clean guardrails, and statistically significant positive lift."
        reason_zh = "无 SRM、样本量充足、护栏正常，且核心收益统计显著正向提升；可上线。"
    else:
        decision = "HOLD"
        reason_en = "Result is statistically inconclusive at the configured alpha; hold or iterate."
        reason_zh = "在当前显著性水平下结果无统计显著性；建议暂缓或迭代新方案。"

    return {
        "experiment": name,
        "decision": decision,
        "exit_code": 2 if (decision == "ROLL_BACK" or srm_failed) else 0,
        "reason_en": reason_en,
        "reason_zh": reason_zh,
        "parameters": {
            "alpha": round(alpha, 6),
            "power": round(power, 6),
            "mde_relative": round(mde_relative, 6),
            "srm_alpha": round(srm_alpha, 6),
            "expected_control_split": round(split_c, 6),
            "max_guardrail_regression_pp": round(max_guardrail_pp, 4),
            "monthly_visitors": round(monthly_visitors, 2),
        },
        "srm": {
            "control_visitors": n_c,
            "variant_visitors": n_v,
            "total_visitors": total_n,
            "expected_control": round(expected_c, 2),
            "expected_variant": round(expected_v, 2),
            "observed_control_pct": round((n_c / total_n) * 100.0, 4),
            "expected_control_pct": round(split_c * 100.0, 4),
            "chi2": round(srm_chi2, 4),
            "p_value": srm_p,
            "alpha": srm_alpha,
            "status": "fail" if srm_failed else "pass",
        },
        "conversion": {
            "control_conversions": conv_c,
            "variant_conversions": conv_v,
            "control_rate": round(cr_c, 6),
            "variant_rate": round(cr_v, 6),
            "absolute_lift": round(abs_lift, 6),
            "absolute_lift_pp": round(abs_lift * 100.0, 4),
            "relative_lift": round(rel_lift, 6) if rel_lift is not None else None,
            "z_stat": round(z_conv, 4),
            "p_value": p_conv,
            "ci95_low": round(ci95_low, 6),
            "ci95_high": round(ci95_high, 6),
            "ci95_low_pp": round(ci95_low * 100.0, 4),
            "ci95_high_pp": round(ci95_high * 100.0, 4),
        },
        "revenue": {
            "variance_mode": "conversion_fallback" if use_conversion_fallback else rpv_mode,
            "control_price": round(price_c, 4),
            "variant_price": round(price_v, 4),
            "control_revenue": round(rev_c, 2),
            "variant_revenue": round(rev_v, 2),
            "control_rpv": round(rpv_c, 6),
            "variant_rpv": round(rpv_v, 6),
            "rpv_delta": round(rpv_delta, 6),
            "rpv_relative_lift": round(rpv_rel_lift, 6) if rpv_rel_lift is not None else None,
            "z_stat": round(z_rpv, 4),
            "p_value": p_rpv,
            "ci95_low": round(rpv_ci95_low, 6),
            "ci95_high": round(rpv_ci95_high, 6),
            "projected_monthly_impact": round(monthly_impact, 2),
            "projected_annual_impact": round(annual_impact, 2),
            "control_net_rpv": round(net_rpv_c, 6) if net_rpv_c is not None else None,
            "variant_net_rpv": round(net_rpv_v, 6) if net_rpv_v is not None else None,
            "net_rpv_delta": round(net_rpv_delta, 6) if net_rpv_delta is not None else None,
        },
        "power": {
            "required_per_arm": int(required_per_arm),
            "required_control": int(required_control),
            "required_variant": int(required_variant),
            "required_total": int(required_total),
            "min_arm_visitors": int(min_arm_n),
            "remaining_per_arm": int(remaining_per_arm),
            "progress_pct": round(progress_ratio * 100.0, 2),
            "underpowered": underpowered,
            "status": "hold" if underpowered else "pass",
        },
        "guardrails": guardrails,
        "findings": findings,
        "caveat": CAVEAT_EN,
        "caveat_zh": CAVEAT_ZH,
    }


def _fmt_p(p: float) -> str:
    if p < 1e-4:
        return f"{p:.2e}"
    return f"{p:.5f}"


def _fmt_signed_usd(value: float, decimals: int = 2) -> str:
    sign = "-" if value < 0.0 else "+"
    return f"{sign}${abs(value):,.{decimals}f}"


def render_markdown(report: dict[str, Any], lang: str = "en") -> str:
    """Render either an experiment evaluation report or a sample-size plan as Markdown."""
    zh = lang.lower().startswith("zh")

    if "sample_size_per_arm" in report and "decision" not in report:
        lines = [
            "# 样本量规划 (paywall-exp-gate)" if zh else "# Sample Size Plan (paywall-exp-gate)",
            "",
            f"| {'指标' if zh else 'Metric'} | {'数值' if zh else 'Value'} |",
            "| :--- | ---: |",
            f"| {'基准转化率' if zh else 'Baseline rate'} | {report['baseline_rate'] * 100.0:.2f}% |",
            f"| {'目标实验组转化率' if zh else 'Target variant rate'} | {report['target_variant_rate'] * 100.0:.2f}% |",
            f"| {'相对 MDE' if zh else 'Relative MDE'} | +{report['mde_relative'] * 100.0:.1f}% (+{report['mde_absolute_pp']:.2f} pp) |",
            f"| alpha / power | {report['alpha']} / {report['power']} |",
            f"| {'每组所需样本量' if zh else 'Required per arm'} | {report['sample_size_per_arm']:,} |",
            f"| {'总所需样本量' if zh else 'Total required'} | {report['total_sample_size']:,} |",
            "",
            f"> {report['caveat_zh'] if zh else report['caveat']}",
        ]
        return "\n".join(lines) + "\n"

    srm = report["srm"]
    conv = report["conversion"]
    rev = report["revenue"]
    pwr = report["power"]
    rel_conv = f"{conv['relative_lift'] * 100.0:+.2f}%" if conv["relative_lift"] is not None else "n/a"
    rel_rpv = f"{rev['rpv_relative_lift'] * 100.0:+.2f}%" if rev["rpv_relative_lift"] is not None else "n/a"

    lines = [
        f"# {'付费墙实验决策报告' if zh else 'Paywall Experiment Gate'}: {report['experiment']}",
        "",
        f"**{'结论' if zh else 'Decision'}: `{report['decision']}`** — "
        f"{report['reason_zh'] if zh else report['reason_en']}",
        "",
        f"| {'检查项' if zh else 'Check'} | {'结果' if zh else 'Result'} |",
        "| :--- | :--- |",
        (
            f"| SRM ({'样本比例' if zh else 'Split'}) | "
            f"{srm['status'].upper()} — {srm['control_visitors']:,} vs {srm['variant_visitors']:,} "
            f"(chi2={srm['chi2']:.2f}, p={_fmt_p(srm['p_value'])}) |"
        ),
        (
            f"| {'转化率' if zh else 'Conversion'} | "
            f"{conv['control_rate'] * 100.0:.2f}% -> {conv['variant_rate'] * 100.0:.2f}% "
            f"({conv['absolute_lift_pp']:+.2f} pp, {rel_conv}, z={conv['z_stat']:.2f}, "
            f"p={_fmt_p(conv['p_value'])}, 95% CI [{conv['ci95_low_pp']:+.2f}, {conv['ci95_high_pp']:+.2f}] pp) |"
        ),
        (
            f"| RPV | "
            f"${rev['control_rpv']:.4f} -> ${rev['variant_rpv']:.4f} "
            f"({_fmt_signed_usd(rev['rpv_delta'], 4)}, {rel_rpv}, z={rev['z_stat']:.2f}, p={_fmt_p(rev['p_value'])}) |"
        ),
        (
            f"| {'预计月度收入影响' if zh else 'Projected monthly impact'} | "
            f"{_fmt_signed_usd(rev['projected_monthly_impact'], 2)}/mo "
            f"({_fmt_signed_usd(rev['projected_annual_impact'], 2)}/yr) |"
        ),
        (
            f"| {'样本功效进度' if zh else 'Power progress'} | "
            f"{pwr['min_arm_visitors']:,} / {pwr['required_per_arm']:,} "
            f"{'每组' if zh else 'per arm'} ({pwr['progress_pct']:.1f}%) |"
        ),
    ]

    for g in report.get("guardrails", []):
        lines.append(
            f"| Guardrail ({g['metric']}) | {g['status'].upper()} — "
            f"{g['control_rate'] * 100.0:.2f}% -> {g['variant_rate'] * 100.0:.2f}% "
            f"({g['delta_pp']:+.2f} pp, max +{g['max_regression_pp']:.2f} pp) |"
        )

    findings = report.get("findings", [])
    lines.append("")
    if findings:
        lines.append(f"## {'发现项' if zh else 'Findings'}")
        for f in findings:
            title = f["title_zh"] if zh else f["title_en"]
            detail = f["detail_zh"] if zh else f["detail_en"]
            lines.append(f"- **`{f['code']}`** ({f['severity']}): {title} — {detail}")
    else:
        lines.append("## " + ("发现项" if zh else "Findings"))
        lines.append("- " + ("无风险发现项。" if zh else "No blocking findings."))

    lines.extend(["", f"> {report['caveat_zh'] if zh else report['caveat']}"])
    return "\n".join(lines) + "\n"


def render_junit(report: dict[str, Any]) -> str:
    """Render an experiment evaluation report as JUnit XML."""
    findings_by_code: dict[str, list[dict[str, Any]]] = {}
    for finding in report.get("findings", []):
        findings_by_code.setdefault(finding["code"], []).append(finding)

    checks = [
        ("PEG101", "srm_check", "high"),
        ("PEG102", "rpv_significance_check", "high"),
        ("PEG103", "guardrails_check", "high"),
        ("PEG104", "sample_power_check", "medium"),
    ]

    failures = 0
    skipped = 0
    suite = ET.Element(
        "testsuite",
        {
            "name": "paywall-exp-gate",
            "tests": str(len(checks)),
            "errors": "0",
        },
    )

    for code, name, default_sev in checks:
        tc = ET.SubElement(suite, "testcase", {"classname": report.get("experiment", "experiment"), "name": f"{name} ({code})"})
        matched = findings_by_code.get(code, [])
        if matched:
            msg = "; ".join(f["title_en"] for f in matched)
            body = "\n".join(f"[{f['code']}] {f['detail_en']}" for f in matched)
            if default_sev == "high":
                failures += 1
                fail_el = ET.SubElement(tc, "failure", {"type": code, "message": msg})
                fail_el.text = body
            else:
                skipped += 1
                skip_el = ET.SubElement(tc, "skipped", {"type": code, "message": msg})
                skip_el.text = body

    suite.set("failures", str(failures))
    suite.set("skipped", str(skipped))
    xml_body = ET.tostring(suite, encoding="unicode")
    return f'<?xml version="1.0" encoding="UTF-8"?>\n{xml_body}\n'
