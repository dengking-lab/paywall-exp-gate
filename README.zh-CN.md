# paywall-exp-gate

零依赖的频率学派付费墙与定价 A/B 实验统计决策门禁（**SHIP** / **HOLD** / **ROLL_BACK**），仅使用 Python 3.10+ 标准库 `math`。

灵感源自 [`adaptyteam/paywall-expert`](https://github.com/adaptyteam/paywall-expert) (MIT)，将“以收入结果为准”的定价实验决策封装为离线 CLI、只读 stdio MCP 服务、Agent Skill 与零外部 CDN 的双语交互计算器。

## 核心能力

- **零运行时依赖**：仅依赖 Python 3.10+ 标准库。
- **样本比例失衡检测 (`PEG101`)**：卡方拟合优度检验（`1 df`，通过 `math.erfc(math.sqrt(chi2 / 2.0))` 计算精确 p 值），`p < 0.001` 时输出 `HOLD` 且 CLI 返回退出码 `2`。
- **双比例 z 检验**：输出对照组/实验组转化率、绝对提升、相对提升、精确双侧 p 值以及 95% 置信区间。
- **RPV 与预计月度收入影响 (`PEG102`)**：基于 `control_price`/`variant_price`（或可选 `control_revenue`/`variant_revenue`）计算单访客收入及月度/年度收益预测；RPV 显著下降时输出 `ROLL_BACK`。
- **护栏检查 (`PEG103`)**：检查退款率与流失率是否超过 `max_guardrail_regression_pp`（默认 `+1.0 pp`）。超出阈值时 `HOLD`，达到阈值 `1.5x` 及以上时 `ROLL_BACK`（退出码 `2`）。
- **样本功效 / 偷看检查 (`PEG104`)**：基于目标 MDE、`alpha=0.05`、`power=0.80` 计算每组所需固定样本量；不足时输出 `HOLD`，避免提前上线。
- **四件套交付**：CLI（`md` / `json` / `junit`，中英双语）、只读 stdio MCP 服务（`2025-03-26`）、`skills/paywall-exp-gate/SKILL.md` 与 `site/index.html` 本地计算器。

> **说明：** 采用固定样本量频率学派统计检验（卡方 SRM、双比例 z 检验、Welch 风格 RPV 近似检验）。若在达到计划样本量前持续偷看结果，本工具不替代序贯检验或贝叶斯检验。

## 快速开始

```bash
# 本地安装（可选，也可直接使用 python3 -m）
pip install -e .

# 规划样本量
paywall-exp-gate plan --baseline 0.04 --mde 0.15 --alpha 0.05 --power 0.80 --format md --lang zh

# 评估实验 JSON
paywall-exp-gate evaluate exp.json --format md --lang zh
paywall-exp-gate evaluate exp.json --format junit
paywall-exp-gate evaluate exp.json --format json

# 启动只读 stdio MCP 服务
paywall-exp-gate mcp
```

### 退出码

| 退出码 | 含义 |
| :--- | :--- |
| `0` | `SHIP`，或非 SRM 导致的 `HOLD` |
| `2` | `ROLL_BACK`，或检测到 SRM 失衡 (`PEG101`) |
| `1` | 输入校验、JSON 解析或文件读取错误 |

## 运行测试

```bash
python3 -W default -m unittest discover -s tests -v
```

## 相关链接

- [在线计算器](https://dengking-lab.github.io/paywall-exp-gate/)
- [OSS Radar](https://dengking-lab.github.io/oss-radar/)
- [prompt-bench-diff](https://dengking-lab.github.io/prompt-bench-diff/)
- [English README](README.md)

## 许可证

MIT — Copyright (c) 2026 dengking-lab。
