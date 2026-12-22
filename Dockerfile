# Agentic Core Observability - AgentCore Runtime image
# Copyright (c) 2026 A Taylor. All rights reserved.
#
# AgentCore Runtime runs ARM64 containers that serve POST /invocations and
# GET /ping on port 8080. Built and pushed to ECR by the CDK stack.

FROM --platform=linux/arm64 public.ecr.aws/docker/library/python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Dependencies first, so code changes don't invalidate this layer.
COPY src/requirements.txt ./requirements.txt
RUN pip install -r requirements.txt

COPY src ./src

RUN useradd --create-home --uid 1000 agent
USER agent

EXPOSE 8080

# ADOT auto-instrumentation sends traces, metrics and logs to CloudWatch.
CMD ["opentelemetry-instrument", "python", "-m", "src.runtime"]
