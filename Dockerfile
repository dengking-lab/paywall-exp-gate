FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY pyproject.toml LICENSE README.md ./
COPY paywall_exp_gate ./paywall_exp_gate

RUN pip install --no-cache-dir --no-deps . \
    && groupadd -g 10001 appgroup \
    && useradd -u 10001 -g appgroup -M -s /usr/sbin/nologin appuser

USER 10001:10001

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
    CMD ["python3", "-c", "import paywall_exp_gate; print(paywall_exp_gate.__version__)"]

ENTRYPOINT ["python3", "-m", "paywall_exp_gate", "mcp"]
