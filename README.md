# Self-Healing CI/CD Agent

[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.111+-green.svg)](https://fastapi.tiangolo.com/)
[![LangGraph](https://img.shields.io/badge/LangGraph-agentic-orange.svg)](https://langchain-ai.github.io/langgraph/)

An autonomous agent that detects GitHub Actions failures, diagnoses root causes with Claude, generates code fixes, opens a Pull Request, and notifies your team on Slack — with no human input after the initial CI failure.

**Author & Contributor:** [iconicvenom](https://github.com/iconicvenom)

---

## Table of Contents

- [Overview](#overview)
- [System Architecture](#system-architecture)
- [How It Works](#how-it-works)
- [Prerequisites](#prerequisites)
- [Installation](#installation)
- [Configuration](#configuration)
- [Usage](#usage)
- [GitHub Webhook Setup](#github-webhook-setup)
- [Local Development with ngrok](#local-development-with-ngrok)
- [Project Structure](#project-structure)
- [Running Tests](#running-tests)
- [Safety & Guardrails](#safety--guardrails)
- [Troubleshooting](#troubleshooting)
- [License](#license)

---

## Overview

When a GitHub Actions workflow fails, this agent:

1. Receives a signed webhook from GitHub
2. Downloads and parses the CI error logs
3. Uses Claude to diagnose the root cause and identify the affected file
4. Generates a corrected version of that file
5. Opens an auto-fix Pull Request on a new branch
6. Posts a structured Block Kit summary to Slack

The entire fix loop runs end-to-end without manual intervention. A confidence gate prevents low-quality diagnoses from opening PRs automatically.

---

## System Architecture

### High-Level Flow

```mermaid
flowchart LR
    subgraph GitHub
        GA[GitHub Actions<br/>Workflow Failure]
        WH[Webhook Event]
        API[GitHub REST API]
    end

    subgraph Agent["Self-Healing Agent (FastAPI)"]
        EP["/webhook/github"]
        HMAC[HMAC Validator]
        LG[LangGraph Orchestrator]
    end

    subgraph Services
        GH[GitHub Service]
        CL[Claude Service]
        SL[Slack Service]
    end

    subgraph External
        ANT[Anthropic API]
        SW[Slack Incoming Webhook]
    end

    GA --> WH --> EP --> HMAC --> LG
    LG --> GH --> API
    LG --> CL --> ANT
    LG --> SL --> SW
    GH -->|Open PR| API
```

### Agent Graph (LangGraph)

```mermaid
flowchart TD
    START([Workflow failure webhook]) --> FL[fetch_logs]
    FL --> D[diagnose]
    D --> FF[fetch_file]
    FF --> GF[generate_fix]
    GF --> OP[open_pr]
    OP --> PS[post_slack]
    PS --> END_NODE([Done])

    FL -.->|error| ERR([Exit early])
    D -.->|error| ERR
    FF -.->|error| ERR
    GF -.->|error| ERR
    OP -.->|low confidence| LC[Slack: manual fix needed]
    LC --> ERR
    OP -.->|error| ERR
    PS -.->|error| ERR
```

### Component Responsibilities

| Component | Role |
|---|---|
| `main.py` | FastAPI app — receives webhooks, validates HMAC, kicks off the agent |
| `agent/orchestrator.py` | LangGraph state machine — wires nodes and conditional error edges |
| `agent/tools.py` | State-transforming tool functions for each pipeline step |
| `services/github_service.py` | Log download, file fetch, branch creation, PR opening |
| `services/claude_service.py` | Failure diagnosis (JSON) and full-file fix generation |
| `services/slack_service.py` | Block Kit notifications for success and low-confidence cases |
| `config.py` | Environment-based settings via `pydantic-settings` |
| `models/schemas.py` | Pydantic models for webhook payloads, diagnosis, and PR data |

### Data Flow

```
Webhook payload
    → AgentInput (workflow run + failed job)
    → raw_logs (fetched from GitHub)
    → DiagnosisResult (root cause, file, confidence)
    → original_file_content (from repo at failing commit)
    → fixed_file_content (Claude-generated)
    → PRResult (branch, URL, number)
    → Slack Block Kit message
```

---

## How It Works

| Step | Node | Action |
|---|---|---|
| 1 | `fetch_logs` | Downloads the zipped CI log archive and extracts plaintext |
| 2 | `diagnose` | Claude analyzes logs and returns structured JSON diagnosis |
| 3 | `fetch_file` | Retrieves the affected file from the failing commit SHA |
| 4 | `generate_fix` | Claude returns the complete corrected file content |
| 5 | `open_pr` | Creates branch, commits fix, opens PR (skipped if confidence < 60%) |
| 6 | `post_slack` | Posts a structured summary with root cause, fix, and PR link |

**Branch naming:** `auto-fix/{run_id}/{file-slug}`

**PR title format:** `[Auto-Fix] {workflow_name}: {fix_description}`

---

## Prerequisites

- **Python 3.11+**
- **GitHub repository** with Actions enabled
- **GitHub Personal Access Token** with `repo` and `workflow` scopes
- **Anthropic API key** (Claude Sonnet 4.6)
- **Slack app** with Incoming Webhooks enabled
- **Public HTTPS endpoint** for the webhook (use ngrok for local dev)

---

## Installation

```bash
git clone https://github.com/iconicvenom/self-healing-agent.git
cd self-healing-agent

python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate

pip install -r requirements.txt
cp .env.example .env
```

> **Note:** If your project path contains special characters (e.g. `:`), create the virtual environment outside the repo:
> ```bash
> python3 -m venv /tmp/self-healing-agent-venv
> source /tmp/self-healing-agent-venv/bin/activate
> ```

---

## Configuration

Edit `.env` with your credentials:

```env
GITHUB_TOKEN=ghp_your_token_here
GITHUB_REPO=yourorg/yourrepo
ANTHROPIC_API_KEY=sk-ant-your_key_here
SLACK_WEBHOOK_URL=https://hooks.slack.com/services/XXX/YYY/ZZZ
WEBHOOK_SECRET=your_webhook_secret
BASE_BRANCH=main
```

| Variable | Required | Description |
|---|---|---|
| `GITHUB_TOKEN` | Yes | PAT with `repo` + `workflow` scope |
| `GITHUB_REPO` | Yes | Target repository (`owner/repo-name`) |
| `ANTHROPIC_API_KEY` | Yes | Anthropic API key for Claude |
| `SLACK_WEBHOOK_URL` | Yes | Slack Incoming Webhook URL |
| `WEBHOOK_SECRET` | Yes | Shared secret for HMAC signature validation |
| `BASE_BRANCH` | No | Base branch for auto-fix PRs (default: `main`) |

### Creating a GitHub Token

1. Go to **GitHub → Settings → Developer settings → Personal access tokens**
2. Generate a token with scopes: `repo`, `workflow`
3. Copy the token into `GITHUB_TOKEN`

### Creating a Slack Webhook

1. Go to [api.slack.com/apps](https://api.slack.com/apps) and create an app
2. Enable **Incoming Webhooks**
3. Add a webhook to your target channel
4. Copy the webhook URL into `SLACK_WEBHOOK_URL`

---

## Usage

### Start the server

```bash
uvicorn main:app --host 0.0.0.0 --port 8000
```

### Verify it's running

```bash
curl http://localhost:8000/health
# {"status":"ok"}
```

### What happens on a CI failure

1. GitHub sends a `workflow_run` event with `conclusion: failure`
2. The agent validates the HMAC signature
3. The LangGraph pipeline runs asynchronously (webhook responds immediately)
4. On success: a PR is opened and Slack is notified
5. On low confidence (< 60%): Slack is notified to fix manually — no PR is opened

### API Endpoints

| Method | Path | Description |
|---|---|---|
| `POST` | `/webhook/github` | Receives GitHub Actions workflow run events |
| `GET` | `/health` | Health check |

---

## GitHub Webhook Setup

1. Open your repository on GitHub
2. Go to **Settings → Webhooks → Add webhook**
3. Configure:

| Field | Value |
|---|---|
| **Payload URL** | `https://your-server.com/webhook/github` |
| **Content type** | `application/json` |
| **Secret** | Same value as `WEBHOOK_SECRET` in `.env` |
| **Events** | Select **Workflow runs** only |

4. Click **Add webhook**
5. Trigger a failing CI run to test the integration

---

## Local Development with ngrok

Expose your local server to receive real GitHub webhooks:

```bash
# Terminal 1 — start the agent
uvicorn main:app --reload --port 8000

# Terminal 2 — expose via ngrok
ngrok http 8000
```

Copy the ngrok HTTPS URL (e.g. `https://abc123.ngrok-free.app`) and set it as your GitHub webhook payload URL:

```
https://abc123.ngrok-free.app/webhook/github
```

---

## Project Structure

```
self-healing-agent/
├── main.py                   # FastAPI webhook receiver
├── config.py                 # Environment settings
├── agent/
│   ├── orchestrator.py       # LangGraph graph definition
│   ├── tools.py              # Pipeline tool functions
│   ├── prompts.py            # Claude system prompts
│   └── state.py              # AgentState TypedDict
├── services/
│   ├── github_service.py     # GitHub API client
│   ├── claude_service.py     # Anthropic API wrapper
│   └── slack_service.py      # Slack webhook poster
├── models/
│   └── schemas.py            # Pydantic models
├── tests/
│   ├── test_agent.py
│   ├── test_github_service.py
│   └── fixtures/
│       ├── sample_webhook.json
│       └── sample_log.txt
├── .env.example
├── requirements.txt
└── README.md
```

---

## Running Tests

```bash
pytest tests/ -v
```

Test coverage includes:

- Claude diagnosis JSON parsing
- Log fetching and state updates
- Error propagation and early graph exit
- Webhook HMAC signature validation
- Full end-to-end agent flow (mocked services)
- Low-confidence PR skip behavior
- GitHub service unit tests

---

## Safety & Guardrails

| Guardrail | Behavior |
|---|---|
| **HMAC validation** | Rejects unsigned or tampered webhook payloads (401) |
| **Confidence gate** | No PR opened when diagnosis confidence is below 60% |
| **Fail-fast errors** | Any node failure stops the graph and logs the error |
| **Human review notice** | Every auto-PR body includes a review-before-merge warning |
| **No direct LLM → GitHub** | Claude only returns text/JSON; all GitHub API calls go through `GitHubService` |

---

## Troubleshooting

| Issue | Fix |
|---|---|
| `401 Invalid signature` | Ensure `WEBHOOK_SECRET` matches the secret in GitHub webhook settings |
| `no failed jobs found` | The workflow may have failed at the workflow level, not a specific job |
| Agent starts but no PR | Check logs — confidence may be below 60%, or Claude may have misidentified the file |
| `externally-managed-environment` | Use a virtual environment (see Installation) |
| venv creation fails | Project path may contain `:` — create venv outside the repo directory |

Check agent output in the terminal running `uvicorn` for step completion and error messages:

```
Agent completed. Steps: ['fetch_logs', 'diagnose', 'fetch_file', 'generate_fix', 'open_pr', 'post_slack']
```

---

## Tech Stack

| Layer | Technology |
|---|---|
| Web server | FastAPI + Uvicorn |
| Agent orchestration | LangGraph |
| LLM | Claude Sonnet 4.6 (Anthropic API) |
| GitHub integration | PyGithub |
| Slack notifications | httpx + Incoming Webhooks |
| Config | pydantic-settings |
| Testing | pytest + pytest-asyncio |

---

## Author

**[iconicvenom](https://github.com/iconicvenom)**

Built an autonomous self-healing CI/CD agent using LangGraph that detects GitHub Actions failures, diagnoses root causes via Claude, generates targeted code fixes, opens a Pull Request, and posts a structured Slack report — with zero human input. Handles HMAC webhook validation, confidence-gated PR creation, and full error recovery across a 6-node agentic graph.

---

## License

MIT License — Copyright (c) [iconicvenom](https://github.com/iconicvenom)
