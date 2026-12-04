# syntax=docker/dockerfile:1
# The Shadow AI demo toolbox: generator, deploy, checks and the AI Risk Advisor checks. Python standard library only, no pip packages.
# Base pinned by digest (python:3.14-slim, multi-arch index): see the decision record for why 3.14 and how it was tested against the whole suite.
ARG PYTHON_IMAGE=python:3.14-slim@sha256:00ebdcac87ebf7fd62576d8bbe8f8f1e94198befcc4e38c4db9671e61e0dfcfe

# ---- stage 1: bake every file the tools would otherwise fetch from GitHub (pinned fixtures, ECS field list, the hooks script). Needs network at BUILD time only.
FROM ${PYTHON_IMAGE} AS bake
ENV PYTHONDONTWRITEBYTECODE=1
WORKDIR /src
COPY generator/ generator/
COPY elastic/sources.json elastic/sources.json
RUN python -m generator.fixtures --fetch-all --dest /baked

# ---- stage 2 (target `tools`, the default and last stage): the Python toolbox. No secrets: configuration and state live outside, in the /work bind mount (SHADOW_AI_HOME).
FROM ${PYTHON_IMAGE} AS tools
ENV TZ=UTC PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app \
    SHADOW_AI_HOME=/work SHADOW_AI_BAKED=/opt/shadow-ai/baked HOME=/tmp
RUN useradd --uid 1000 --user-group --home-dir /nonexistent --no-create-home --shell /usr/sbin/nologin demo \
 && mkdir -p /work && chown 1000:1000 /work
WORKDIR /app
COPY --from=bake /baked /opt/shadow-ai/baked
COPY generator/ generator/
COPY scripts/ scripts/
COPY elastic/ elastic/
COPY guide/ guide/
COPY docs/demo-prompts.md docs/
USER 1000:1000
ENTRYPOINT ["python", "/app/scripts/demo_cli.py"]
CMD ["help"]
