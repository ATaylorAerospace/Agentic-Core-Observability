![Agentic Core Observability architecture](docs/agenticworkflow.png)

# 🔭 Agentic Core Observability

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12+-blue.svg)](https://python.org)
[![AWS Bedrock](https://img.shields.io/badge/AWS-Bedrock-FF9900?logo=amazonaws&logoColor=white)](https://aws.amazon.com/bedrock/)
[![Strands SDK](https://img.shields.io/badge/Strands-SDK-blueviolet)](https://github.com/strands-agents/sdk-python)
[![AgentCore](https://img.shields.io/badge/AgentCore-Runtime-orange?logo=amazonaws&logoColor=white)](https://aws.amazon.com/agentcore/)
[![Contact A Taylor](https://img.shields.io/badge/Contact-A%20Taylor-brightgreen?logo=mail.ru&logoColor=white)](https://ataylor.getform.com/5w8wz)

> **Advanced AI architecture demonstrating enterprise orchestration using Strands SDK on Amazon Bedrock AgentCore: Runtime, Memory, Code Interpreter and Web Search.**

*Multi agent routing · Observability tracing · Hallucination detection · AgentCore Memory · AgentCore Runtime*

---

## 💡 The Problem

Multi-agent systems are powerful — but opaque. When a supervisor routes tasks to specialist agents, you have no visibility into why it chose a particular path, whether it is stuck in a loop, or if confidence is degrading. Silent hallucination spirals burn tokens and produce garbage. Without end-to-end tracing, debugging agent workflows is guesswork.

---

## ✨ The Solution

Wire up a Strands SDK supervisor that routes tasks to specialized agents, deploy the whole thing on Amazon Bedrock AgentCore Runtime with AgentCore Memory baked in, and give each specialist AgentCore's managed tools: Web Search for the Researcher and a sandboxed Code Interpreter for the Analyst. Then wrap every layer in observability so you can actually see what your agents are doing and catch them before they spin out.

| Layer | What It Does | Status |
|-------|-------------|--------|
| 🧠 **Supervisor Agent** | Intent classification and routing (RESEARCH / ANALYSIS / GENERAL) | ✅ Live |
| 🔍 **Researcher Agent** | Live, cited sources via AgentCore Web Search + HTTP requests | ✅ Live |
| 📊 **Analyst Agent** | Runs real code in an AgentCore Code Interpreter sandbox | ✅ Live |
| 💾 **AgentCore Memory** | Facts and preferences recalled automatically across sessions | ✅ Live |
| 🛡️ **Hallucination Guard** | Loop detection and circuit-breaking on repetitive patterns | ✅ Live |
| 📈 **Observability Stack** | OpenTelemetry (ADOT) tracing, CloudWatch GenAI Observability, structured logs | ✅ Live |

---

## 🏗️ Architecture

```
                     +---------------------+
                     |   User / Client     |
                     +----------+----------+
                                | InvokeAgentRuntime
                                v
  AgentCore Runtime  +----------+----------+       +-----------------+
  (one Supervisor    |  Supervisor Agent    |<----->| AgentCore Memory|
   per user session) |  (Strands SDK)       |       | facts + prefs   |
                     +----+----------+-----+       +-----------------+
         delegate_research|          |delegate_analysis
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

**Supervisor Agent** receives every request, classifies intent (RESEARCH / ANALYSIS / GENERAL), and hands work to the right specialist through its `delegate_research` and `delegate_analysis` tools. It maintains a bounded execution trace and runs hallucination-loop detection on every step. Each user session gets its own Supervisor, so conversations, sandboxes and memories never mix between users.

**Researcher Agent** gathers information from authoritative sources with AgentCore Web Search and calls APIs or specific URLs with `http_request`, citing the URL of every source.

**Analyst Agent** interprets data and identifies trends by running code in an AgentCore Code Interpreter sandbox instead of estimating.

**AgentCore Memory** stores facts and user preferences (report format, preferred sources, analysis depth). Relevant memories are injected into context automatically and new ones are extracted from each conversation, so the system gets smarter with each session.

> **Why AgentCore?** Version 1 used managed Bedrock Agents, which AWS put in maintenance mode on 2026-06-30. AWS recommends AgentCore instead, and for custom multi-agent orchestration like this, code-defined Strands agents on AgentCore Runtime.

For the full technical breakdown, see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

---

## 🎯 Use Cases

### 1. Enterprise Research Automation

Deploy the Researcher Agent to continuously monitor and synthesize information from multiple sources — regulatory filings, competitor announcements, market reports — with full provenance tracking and a cited source URL on every finding.

### 2. Real-Time Operational Analytics

Route live telemetry and business metrics through the Analyst Agent for automated trend detection, anomaly flagging, and comparison analysis. The sandboxed Code Interpreter executes custom Python analyses on demand without infrastructure risk.

### 3. AI-Augmented Customer Support

Use the Supervisor's intent classification to triage incoming requests, recall relevant customer context from AgentCore Memory, and generate grounded responses. Hallucination loop detection ensures the system never spirals into fabricated answers.

### 4. Multi-Agent DevOps Orchestration

Coordinate incident response across specialized agents — one researches known issues and vendor advisories via Web Search and HTTP APIs, another analyzes error patterns in the Code Interpreter, while AgentCore Memory recalls past incident resolutions and runbooks for faster MTTR.

---

## 🚀 Quick Start

### Prerequisites

- Python 3.12+
- AWS CLI configured with valid credentials
- Access to Amazon Bedrock models and Amazon Bedrock AgentCore
- Docker and Node.js (for `cdk deploy`, which builds the ARM64 image)

### Installation

```bash
# Clone the repository
git clone https://github.com/ATaylorAerospace/Agentic-Core-Observability.git
cd Agentic-Core-Observability

# Install as an editable package (recommended)
pip install -e .

# Or install dependencies directly
pip install -r src/requirements.txt

# Verify your environment
python -m tests.test_connection
```

### Run the Agent Locally

```bash
# Interactive mode
python -m src.app

# With custom configuration
python -m src.app --model-id us.anthropic.claude-sonnet-5-6 --region us-east-1 --user-id your-user-id
```

Local runs call the same AgentCore Web Search and Code Interpreter services, so your AWS identity needs those permissions too. Set these environment variables to change defaults without editing code:

| Variable | Default | Purpose |
|---|---|---|
| `BEDROCK_MODEL_ID` | `us.anthropic.claude-sonnet-5-6` | Model / inference profile for all agents (and the CDK stack) |
| `AWS_REGION` | `us-east-1` | Bedrock and AgentCore region |
| `AGENTCORE_MEMORY_ID` | *(unset: no memory)* | AgentCore Memory resource; the `MemoryId` stack output |
| `CODE_INTERPRETER_ID` | `aws.codeinterpreter.v1` | Code Interpreter to use (AWS-managed by default) |
| `LOG_LEVEL` | `INFO` | Application log level |

### Deploy to AgentCore

```bash
cd cdk
pip install -r requirements.txt
cdk bootstrap
cdk deploy
```

The stack builds the ARM64 container, pushes it to Amazon ECR, and creates the AgentCore Runtime, the AgentCore Memory resource and a least-privilege execution role. It outputs `AgentRuntimeArn`, `AgentRuntimeId` and `MemoryId`. Enable CloudWatch Transaction Search once per account and Region so traces show up in CloudWatch GenAI Observability.

Invoke the deployed agent with the `bedrock-agentcore` `InvokeAgentRuntime` API, passing a payload such as `{"prompt": "...", "user_id": "..."}`. Each runtime session gets its own Supervisor.

### Verify the Connection

Run the built-in test script to check that everything is wired up:

```bash
python -m tests.test_connection
```

This runs 5 checks: AWS credentials, Bedrock model access, Strands SDK import, Supervisor initialization, and tool registration. Green across the board means you are good to go.

---

## 🛠️ Multi-Protocol Tooling

This repository demonstrates three distinct integration patterns running in a single workflow:

| Protocol | Component | Purpose |
|---|---|---|
| **Strands Native** | Supervisor, Researcher, Analyst | Direct tool invocation via `@tool` decorators and Strands vended tools |
| **AgentCore Built-in Tools** | Web Search, Code Interpreter | Live cited search and sandboxed code execution, fully AWS-managed |
| **AgentCore Memory** | Supervisor | Automatic recall and server-side extraction through a Strands `MemoryManager` |

### Tool Registry

- `delegate_research` / `delegate_analysis` - Supervisor tools that hand a task to the Researcher or Analyst agent (each delegation starts from a fresh sub-agent history)
- `web_search` - AgentCore Web Search: live results with title, URL, snippet and publish date
- `http_request` - Direct HTTP calls (Strands vended tool)
- `run_code` - AgentCore Code Interpreter: Python, JavaScript or TypeScript in a per-session sandbox

---

## 📊 Observability & Tracing

This is the heart of the project. Every agent interaction is observable at multiple levels:

### Hallucination Loop Detection

The Supervisor monitors its own execution trace for repetitive routing patterns. When the same action fires with the same input 5 times in a row, the circuit breaks. Different requests in a row are never mistaken for a loop. Delegations are recorded *before* the sub-agent runs, so a looping delegation is stopped before it spends more tokens:

```python
# The agent stops itself and tells you why
{
    "response": "I detected a repetitive pattern in my reasoning and stopped...",
    "loop_detected": true,
    "trace": [...]
}
```

No more silent hallucination spirals burning tokens in a loop. The agent catches itself, stops, and gives you a transparent explanation.

### Tool Status

Every tool result carries a `status` of `ok` or `error`. A failed AWS call comes back to the model as an error instead of aborting the turn, so the agent can say what it could not verify. A `_is_low_confidence()` helper (default floor 0.85) is available for scoring sources.

### Trace Inspection

Pull the execution trace at any time during an interactive session. Every trace entry includes a UTC timestamp for latency analysis and event correlation. The trace keeps the newest 1,000 entries so long sessions don't grow memory without limit:

```
You > trace
[
  {
    "action": "supervisor_response",
    "input_preview": "Research the latest trends in...",
    "session_id": "a1b2c3d4-...",
    "user_id": "default",
    "timestamp": "2026-03-28T14:32:01.456789+00:00"
  }
]
```

### OpenTelemetry Tracing (ADOT)

The container starts under `opentelemetry-instrument` from the AWS Distro for OpenTelemetry, so every model call, tool call and agent step appears as a span in CloudWatch GenAI Observability, with token usage. This replaces the AWS X-Ray SDK, which AWS put in maintenance mode.

### Structured Logging

AgentCore Runtime writes JSON logs with request and session IDs to `/aws/bedrock-agentcore/runtimes/...`. Query patterns across sessions using CloudWatch Log Insights. The log level follows the `LOG_LEVEL` environment variable.

---

## 🧩 Components

### 🧠 Supervisor Agent (`src/agents/supervisor.py`)
Receives every request, classifies intent, and routes to specialists through the `delegate_research` and `delegate_analysis` tools. Maintains a bounded execution trace with UTC timestamps and runs hallucination-loop detection on every step, including inside delegations.

### 🛠️ AgentCore Tools (`src/agents/tools.py`)
`web_search` (AgentCore Web Search) and `run_code` (AgentCore Code Interpreter). Results are trimmed to keep token use down, and expired sandbox sessions restart automatically.

### 💾 AgentCore Memory (`src/agents/memory.py`)
Attaches AgentCore Memory to the Supervisor through a Strands `MemoryManager`, scoped to the user. Optional: without `AGENTCORE_MEMORY_ID` the agent runs without memory.

### 🚪 Entry Points (`src/app.py`, `src/runtime.py`)
`src/runtime.py` serves the agent on AgentCore Runtime (`POST /invocations`, `GET /ping`). `invoke()` keeps one Supervisor per user session. `python -m src.app` is the local interactive loop, which stays alive through transient errors such as throttling.

### 🐳 Container (`Dockerfile`)
ARM64 image that AgentCore Runtime runs as a non-root user, started under ADOT.

### 📋 AgentCore Config (`.agentcore/config.yaml`)
Reference settings for the runtime, memory strategies, tools and observability, kept in sync with the CDK stack.

### 🏗️ CDK Infrastructure (`cdk/agent_stack.py`)
AgentCore Runtime, AgentCore Memory, the ECR container image and a least-privilege execution role, with stack outputs for the runtime and memory IDs. The `cdk/cdk.json` file provides CDK CLI compatibility for `cdk synth`, `cdk diff`, and `cdk deploy`.

### 🧪 Tests (`tests/`)
- `test_connection.py` - 5-point environment check: AWS credentials, Bedrock access, SDK import, Supervisor init and tool registration
- `test_hallucination_loop.py` - Loop detection edge cases, delegation, the bounded trace and per-user isolation
- `test_agentcore.py` - Web Search and Code Interpreter tools, memory wiring, the runtime entrypoint and the CDK stack

All tests except the live AWS checks run offline, with no credentials needed.

---

## 📁 Repository Structure

```
Agentic-Core-Observability/
├── .agentcore/
│   └── config.yaml              # AgentCore runtime, memory, tools and observability settings
├── src/
│   ├── agents/
│   │   ├── __init__.py          # Module exports
│   │   ├── supervisor.py        # Strands Supervisor/Orchestrator agent
│   │   ├── tools.py             # AgentCore Web Search + Code Interpreter tools
│   │   └── memory.py            # AgentCore Memory integration
│   ├── app.py                   # Request handler + local interactive loop
│   ├── runtime.py               # AgentCore Runtime server
│   └── requirements.txt         # Runtime dependencies
├── cdk/
│   ├── app.py                   # CDK application entry
│   ├── agent_stack.py           # AgentCore Runtime, Memory, ECR image, IAM
│   ├── cdk.json                 # CDK CLI configuration
│   └── requirements.txt         # Infrastructure dependencies
├── docs/
│   ├── ARCHITECTURE.md          # Detailed architecture documentation
│   ├── agenticworkflow.png      # Architecture diagram shown above
│   └── agenticworkflow.html     # Diagram source (render to PNG at 2x)
├── tests/
│   ├── __init__.py              # Test package init
│   ├── test_connection.py       # Environment and connection verification
│   ├── test_hallucination_loop.py  # Loop detection, delegation and isolation tests
│   └── test_agentcore.py        # AgentCore tools, memory, runtime and stack tests
├── Dockerfile                   # ARM64 AgentCore Runtime image
├── .dockerignore                # Keeps the image to src/ only
├── .gitignore                   # Git ignore rules for Python, IDE, CDK, OS files
├── pyproject.toml               # Modern Python packaging and tool configuration
├── CONTRIBUTING.md              # Contribution guidelines and PR workflow
├── LICENSE
└── README.md
```

---

## 🔐 Security

- The runtime role can only be assumed by AgentCore acting for your own account and Region (`aws:SourceAccount` and `aws:SourceArn` conditions)
- The role grants only what the agent calls: model invocation, its own memory resource, the Code Interpreter, Web Search, logs and telemetry
- Code runs in an AgentCore Code Interpreter sandbox, never on the host, and sandboxes are never shared between users
- Each user session has its own conversation history and memory scope
- The container runs as a non-root user
- No credentials stored in code; the runtime uses its IAM role

---

## 🧪 Testing

```bash
# Verify environment and connections
python -m tests.test_connection

# Run the full test suite with pytest
pytest tests/ -v

# Run only hallucination loop detection tests
pytest tests/test_hallucination_loop.py -v

# Run only the AgentCore tools, memory, runtime and stack tests
pytest tests/test_agentcore.py -v

# Run with coverage reporting
pytest tests/ -v --cov=src --cov-report=term-missing
```

---

## 🤝 Contributing

Contributions are welcome! Please read [CONTRIBUTING.md](CONTRIBUTING.md) for the development setup, branching strategy, and PR guidelines before submitting changes.

---

## 📜 License

This project is licensed under the MIT License. See [LICENSE](LICENSE) for details.

Copyright (c) 2026 A Taylor. All rights reserved.

---

## 📬 Contact

Have questions, ideas, or want to collaborate? Reach out directly:

<p align="center">
  <a href="https://ataylor.getform.com/5w8wz">
    <img src="https://img.shields.io/badge/Contact_A_Taylor-Get_In_Touch-brightgreen?logo=mail.ru&logoColor=white" alt="Contact A Taylor" />
  </a>
</p>

---

**A Taylor** · [Contact](https://ataylor.getform.com/5w8wz)
