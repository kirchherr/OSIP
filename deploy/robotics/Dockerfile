FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim@sha256:e5b65587bce7de595f299855d7385fe7fca39b8a74baa261ba1b7147afa78e58 AS base
WORKDIR /opt/osip
ENV UV_PROJECT_ENVIRONMENT=/opt/venv UV_LINK_MODE=copy

FROM base AS dependencies
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

FROM base AS runtime
ENV PATH="/opt/venv/bin:${PATH}" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    PYTHONPATH="/opt/osip/packages/osip:/opt/osip/packages/bus:/opt/osip/packages/context_engine:/opt/osip/packages/decision_runtime:/opt/osip/packages/profiles:/opt/osip/packages/model_plugins:/opt/osip/packages/gateway:/opt/osip/packages/simulators:/opt/osip/packages/benchmarks"
COPY --from=dependencies /opt/venv /opt/venv
COPY packages/osip packages/osip
COPY packages/bus packages/bus
COPY packages/context_engine packages/context_engine
COPY packages/decision_runtime packages/decision_runtime
COPY packages/profiles packages/profiles
COPY packages/model_plugins packages/model_plugins
COPY packages/gateway packages/gateway
COPY packages/simulators packages/simulators
COPY packages/benchmarks/omnisense_pilot_study packages/benchmarks/omnisense_pilot_study
COPY scenarios/physical-ai scenarios/physical-ai
COPY LICENSE ./
USER 65532:65532
EXPOSE 8000
HEALTHCHECK --interval=5s --timeout=3s --start-period=10s --retries=5 \
    CMD ["python", "-c", "import http.client; c=http.client.HTTPConnection('127.0.0.1',8000,timeout=2); c.request('GET','/healthz'); exit(0 if c.getresponse().status == 200 else 1)"]
CMD ["uvicorn", "omnisense_gateway.robotics_pilot:create_pilot", "--factory", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-proxy-headers"]

FROM runtime AS marker-lab
USER root
COPY simulation/marker_lab/requirements.lock marker_lab/
RUN uv pip install --python /opt/venv/bin/python --only-binary :all: --require-hashes -r marker_lab/requirements.lock
COPY simulation/marker_lab/ marker_lab/
USER 65532:65532

# Default build stays hardware- and simulator-independent.
FROM runtime AS pilot
