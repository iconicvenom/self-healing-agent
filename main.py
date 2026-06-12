import asyncio
import hashlib
import hmac
import json

from fastapi import FastAPI, Header, HTTPException, Request

from agent.orchestrator import agent
from agent.state import AgentState
from config import settings
from models.schemas import AgentInput, FailedJob, WorkflowRun
from services.github_service import GitHubService

app = FastAPI(title="Self-Healing CI/CD Agent")


@app.post("/webhook/github")
async def github_webhook(
    request: Request,
    x_hub_signature_256: str = Header(None),
):
    body = await request.body()

    expected = "sha256=" + hmac.new(
        settings.WEBHOOK_SECRET.encode(),
        body,
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(expected, x_hub_signature_256 or ""):
        raise HTTPException(status_code=401, detail="Invalid signature")

    payload = json.loads(body)

    if payload.get("action") != "completed":
        return {"status": "ignored"}

    run = payload.get("workflow_run", {})
    if run.get("conclusion") != "failure":
        return {"status": "ignored"}

    github = GitHubService(settings.GITHUB_TOKEN, settings.GITHUB_REPO)
    run_id = run["id"]
    failed_jobs = github.get_failed_jobs(run_id)
    if not failed_jobs:
        return {"status": "no failed jobs found"}

    agent_input = AgentInput(
        workflow_run=WorkflowRun(
            run_id=run_id,
            workflow_name=run["name"],
            branch=run["head_branch"],
            commit_sha=run["head_sha"],
            html_url=run["html_url"],
            conclusion=run["conclusion"],
        ),
        failed_job=failed_jobs[0],
        raw_logs="",
    )

    initial_state: AgentState = {
        "input": agent_input,
        "diagnosis": None,
        "original_file_content": None,
        "fixed_file_content": None,
        "pr_result": None,
        "slack_posted": False,
        "error": None,
        "steps_completed": [],
    }
    asyncio.create_task(run_agent(initial_state))
    return {"status": "agent_started", "run_id": run_id}


async def run_agent(state: AgentState):
    result = await agent.ainvoke(state)
    print(f"Agent completed. Steps: {result['steps_completed']}")
    if result.get("error"):
        print(f"Agent error: {result['error']}")


@app.get("/health")
async def health():
    return {"status": "ok"}
