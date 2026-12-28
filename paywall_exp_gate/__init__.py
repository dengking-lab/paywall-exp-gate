"""Zero-dependency frequentist paywall and pricing A/B experiment decision gate."""

from .core import (
    CAVEAT_EN,
    CAVEAT_ZH,
    evaluate_experiment,
    plan_sample_size,
    render_junit,
    render_markdown,
)

__all__ = [
    "CAVEAT_EN",
    "CAVEAT_ZH",
    "evaluate_experiment",
    "plan_sample_size",
    "render_junit",
    "render_markdown",
    "__version__",
]

__version__ = "0.1.0"
