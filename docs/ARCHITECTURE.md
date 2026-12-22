# Architecture Overview

**Project:** Agentic Core Observability
**Author:** A Taylor
**Version:** 2.0.0

---

## High-Level Design

Agentic Core Observability is a multi-agent system built with the Strands
Agents SDK and run on Amazon Bedrock AgentCore. AgentCore supplies the
hosting, memory, tools and observability; the repository supplies the
orchestration logic and the guard rails around it.

```
                          +---------------------+
                          |   User / Client     |
                          +----------+----------+
                                     | InvokeAgentRuntime
                                     v
   AgentCore Runtime      +----------+----------+       +-----------------+
   (one Supervisor per    |  Supervisor Agent    |<----->| AgentCore Memory|
    user session)         |  (Strands SDK)       |       | facts + prefs   |
                          +----+----------+-----+       +-----------------+
             delegate_research |          | delegate_analysis
                          +----v----+  +--v--------+
                          |Researcher|  |  Analyst  |
                          |  Agent   |  |   Agent   |
                          +----+-----+  +-----+-----+
                               |              |
                 +-------------+--+   +-------+--------+
                 | AgentCore Web  |   | AgentCore Code |
                 | Search + HTTP  |   | Interpreter    |
                 +----------------+   +----------------+
```

This follows AWS's "code-defined agents on AgentCore" path. It replaces the
managed Bedrock Agents used by version 1, which AWS put in maintenance mode on
2026-06-30 in favour of AgentCore.

## Component Breakdown

### 1. Supervisor Agent (Strands SDK)

The Supervisor is the orchestration layer. It receives every user request,
classifies it by intent (RESEARCH, ANALYSIS, or GENERAL), and delegates to the
appropriate specialist agent.

- **Framework:** Strands Agents SDK
- **Model:** Amazon Bedrock, default `us.anthropic.claude-sonnet-5-6` (set `BEDROCK_MODEL_ID` to change it)
- **Responsibilities:**
  - Intent classification and task routing via the `delegate_research` and
    `delegate_analysis` tools (each delegation starts the sub-agent from a
    fresh history, so earlier tasks are not re-sent as tokens)
  - Execution trace management
  - Hallucination-loop detection and circuit breaking
- **Isolation:** one Supervisor per user session, so conversation history,
  the code sandbox and memory scope are never shared between users

### 2. Researcher Agent

Handles information gathering with live, cited sources.

- **Tools:** `web_search` (AgentCore Web Search), `http_request` (Strands vended tool)
- Results are trimmed to short snippets to keep token use down; every source
  keeps its URL for citation

### 3. Analyst Agent

Handles data interpretation and trend analysis by running code instead of
estimating.

- **Tool:** `run_code` (AgentCore Code Interpreter: Python, JavaScript, TypeScript)
- One sandbox session per user session, started on first use and restarted
  once automatically if it has expired; variables persist between calls

### 4. AgentCore Memory

Long-term, user-scoped memory attached to the Supervisor through a Strands
`MemoryManager`. Relevant memories are injected into context automatically,
and conversation turns are extracted server-side, so the model never has to
remember to call a memory tool.

- **Strategies:** semantic facts (`/facts/{actorId}`) and user preferences
  (`/preferences/{actorId}`)
- **Event retention:** 90 days
- **Optional:** without `AGENTCORE_MEMORY_ID` the agent runs without memory

### 5. AgentCore Runtime

Hosts the agents as an ARM64 container (`Dockerfile`). `src/runtime.py`
serves `POST /invocations` and `GET /ping` with `BedrockAgentCoreApp` and
scopes each request to its runtime session.

## Observability and Hallucination Detection

The platform implements multi-layer observability:

1. **Execution Tracing:** Every agent action is recorded in a structured trace
   that keeps the newest 1,000 entries. Traces include action type, input
   preview, session ID, and timestamps.

2. **Hallucination-Loop Detection:** The Supervisor monitors its own trace for
   repetitive routing patterns. If the same action is taken with the same
   input 5 times in succession, the loop is broken and the user receives a
   transparent explanation. Delegations are recorded before the sub-agent
   runs, so a looping delegation is blocked before it spends more tokens.

3. **Tool status:** Every tool result carries a `status` (`ok` or `error`).
   Failed AWS calls come back to the model as errors instead of aborting the
   turn, so the agent can say what it could not verify. A `_is_low_confidence`
   helper (0.85 floor) is available for scoring sources.

4. **OpenTelemetry tracing (ADOT):** The container runs under
   `opentelemetry-instrument`, so model calls, tool calls and agent steps
   appear in CloudWatch GenAI Observability. This replaces the AWS X-Ray SDK,
   which is in maintenance mode.

5. **Structured Logging:** AgentCore Runtime writes JSON logs with request and
   session IDs to `/aws/bedrock-agentcore/runtimes/...`.

## Deployment

Infrastructure is defined as code using AWS CDK (Python). A single
`cdk deploy` provisions:

- The container image, built for ARM64 and pushed to Amazon ECR
- An AgentCore Runtime running that image
- An AgentCore Memory resource with the facts and preferences strategies
- A least-privilege execution role for the runtime
- Stack outputs: `AgentRuntimeArn`, `AgentRuntimeId`, `MemoryId`

Code Interpreter and Web Search are AWS-managed AgentCore tools, so they need
IAM permissions but no resources. CloudWatch Transaction Search must be
enabled once per account and Region for traces to appear.

## Security

- The runtime role can only be assumed by AgentCore acting for your own
  account and Region (`aws:SourceAccount` and `aws:SourceArn` conditions)
- The role grants only the calls the agent makes: model invocation, its own
  memory resource, the Code Interpreter, Web Search, logs and telemetry
- Code runs in an AgentCore Code Interpreter sandbox, never on the host, and
  sandboxes are not shared between users
- The container runs as a non-root user
- No credentials are stored in code; the runtime uses its IAM role
