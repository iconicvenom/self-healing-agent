import hashlib
import hmac
import json
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from agent.orchestrator import build_graph
from agent.tools import fetch_file_tool, fetch_logs_tool
from config import settings
from models.schemas import (
    AgentInput,
    DiagnosisResult,
    FailedJob,
    PRResult,
    WorkflowRun,
)
from services.claude_service import ClaudeService


def _make_agent_input(raw_logs: str = "") -> AgentInput:
    return AgentInput(
        workflow_run=WorkflowRun(
            run_id=12345678901,
            workflow_name="CI",
            branch="feature/add-user-auth",
            commit_sha="abc123def456789012345678901234567890abcd",
            html_url="https://github.com/testorg/testrepo/actions/runs/12345678901",
            conclusion="failure",
        ),
        failed_job=FailedJob(
            job_id=987654321,
            job_name="test",
            steps=["Run pytest"],
        ),
        raw_logs=raw_logs,
    )


def _make_initial_state(raw_logs: str = "") -> dict:
    return {
        "input": _make_agent_input(raw_logs),
        "diagnosis": None,
        "original_file_content": None,
        "fixed_file_content": None,
        "pr_result": None,
        "slack_posted": False,
        "error": None,
        "steps_completed": [],
    }


def test_diagnose_failure(sample_log):
    diagnosis_json = json.dumps(
        {
            "root_cause": "Missing user_service module",
            "affected_file": "app/services/user_service.py",
            "fix_description": "Create the missing user_service module",
            "confidence": 0.92,
        }
    )

    mock_response = MagicMock()
    mock_response.content = [MagicMock(text=diagnosis_json)]

    mock_client = MagicMock()
    mock_client.messages.create.return_value = mock_response

    with patch("services.claude_service.anthropic.Anthropic", return_value=mock_client):
        service = ClaudeService(api_key="test-key")
        agent_input = _make_agent_input(raw_logs=sample_log)
        result = service.diagnose_failure(agent_input)

    assert isinstance(result, DiagnosisResult)
    assert result.root_cause == "Missing user_service module"
    assert result.affected_file == "app/services/user_service.py"
    assert result.confidence == 0.92


@pytest.mark.asyncio
async def test_fetch_logs_tool(sample_log):
    state = _make_initial_state()

    with patch("agent.tools._github") as mock_github_factory:
        mock_github = MagicMock()
        mock_github.get_workflow_run_logs.return_value = sample_log
        mock_github_factory.return_value = mock_github

        update = await fetch_logs_tool(state)

    assert "error" not in update
    assert sample_log in update["input"].raw_logs
    assert update["steps_completed"] == ["fetch_logs"]


@pytest.mark.asyncio
async def test_error_propagation():
    diagnosis = DiagnosisResult(
        root_cause="Missing module",
        affected_file="app/services/user_service.py",
        fix_description="Add module",
        confidence=0.9,
    )
    state = _make_initial_state(raw_logs="log content")
    state["diagnosis"] = diagnosis

    with patch("agent.tools._github") as mock_github_factory:
        mock_github = MagicMock()
        mock_github.get_file_content.side_effect = RuntimeError("File not found")
        mock_github_factory.return_value = mock_github

        update = await fetch_file_tool(state)

    assert update["error"] == "File not found"

    graph = build_graph()
    full_state = _make_initial_state(raw_logs="log content")
    full_state["diagnosis"] = diagnosis

    with (
        patch("agent.tools._github") as mock_github_factory,
        patch("agent.tools._claude") as mock_claude_factory,
        patch("agent.tools._slack") as mock_slack_factory,
    ):
        mock_github = MagicMock()
        mock_github.get_workflow_run_logs.return_value = "logs"
        mock_github.get_file_content.side_effect = RuntimeError("File not found")
        mock_github_factory.return_value = mock_github

        mock_claude = MagicMock()
        mock_claude_factory.return_value = mock_claude
        mock_slack_factory.return_value = MagicMock()

        result = await graph.ainvoke(full_state)

    assert result.get("error") == "File not found"
    assert "fetch_file" not in result["steps_completed"]
    assert result.get("pr_result") is None
    assert result["slack_posted"] is False


def test_webhook_signature_validation():
    from main import app

    payload = {"action": "completed", "workflow_run": {"conclusion": "failure"}}
    body = json.dumps(payload).encode()

    client = TestClient(app)
    response = client.post(
        "/webhook/github",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Hub-Signature-256": "sha256=invalid",
        },
    )

    assert response.status_code == 401


def test_webhook_valid_signature_ignored_event():
    from main import app

    payload = {"action": "queued", "workflow_run": {"conclusion": "failure"}}
    body = json.dumps(payload).encode()
    signature = "sha256=" + hmac.new(
        settings.WEBHOOK_SECRET.encode(),
        body,
        hashlib.sha256,
    ).hexdigest()

    client = TestClient(app)
    response = client.post(
        "/webhook/github",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Hub-Signature-256": signature,
        },
    )

    assert response.status_code == 200
    assert response.json()["status"] == "ignored"


@pytest.mark.asyncio
async def test_full_agent_flow(sample_log):
    diagnosis = DiagnosisResult(
        root_cause="Missing user_service module",
        affected_file="app/services/user_service.py",
        fix_description="Create the missing user_service module with create_user function",
        confidence=0.92,
    )
    pr_result = PRResult(
        pr_url="https://github.com/testorg/testrepo/pull/42",
        pr_number=42,
        branch_name="auto-fix/12345678901/app-services-user-service",
        diff_summary="[Auto-Fix] CI: Create the missing user_service module",
    )

    original_content = "# placeholder\n"
    fixed_content = "def create_user(name: str) -> dict:\n    return {'name': name}\n"

    graph = build_graph()
    state = _make_initial_state()

    with (
        patch("agent.tools._github") as mock_github_factory,
        patch("agent.tools._claude") as mock_claude_factory,
        patch("agent.tools._slack") as mock_slack_factory,
    ):
        mock_github = MagicMock()
        mock_github.get_workflow_run_logs.return_value = sample_log
        mock_github.get_file_content.return_value = (original_content, "filesha123")
        mock_github.open_pull_request.return_value = pr_result
        mock_github_factory.return_value = mock_github

        mock_claude = MagicMock()
        mock_claude.diagnose_failure.return_value = diagnosis
        mock_claude.generate_fix.return_value = fixed_content
        mock_claude_factory.return_value = mock_claude

        mock_slack = MagicMock()
        mock_slack_factory.return_value = mock_slack

        result = await graph.ainvoke(state)

    assert result.get("error") is None
    assert result["pr_result"] == pr_result
    assert result["slack_posted"] is True
    assert result["steps_completed"] == [
        "fetch_logs",
        "diagnose",
        "fetch_file",
        "generate_fix",
        "open_pr",
        "post_slack",
    ]
    mock_github.create_branch.assert_called_once()
    mock_github.update_file.assert_called_once()
    mock_slack.post_summary.assert_called_once()


@pytest.mark.asyncio
async def test_low_confidence_skips_pr():
    diagnosis = DiagnosisResult(
        root_cause="Unclear failure",
        affected_file="app/main.py",
        fix_description="Unknown fix",
        confidence=0.4,
    )

    graph = build_graph()
    state = _make_initial_state(raw_logs="some logs")

    with (
        patch("agent.tools._github") as mock_github_factory,
        patch("agent.tools._claude") as mock_claude_factory,
        patch("agent.tools._slack") as mock_slack_factory,
    ):
        mock_github = MagicMock()
        mock_github.get_workflow_run_logs.return_value = "logs"
        mock_github.get_file_content.return_value = ("content", "sha")
        mock_github_factory.return_value = mock_github

        mock_claude = MagicMock()
        mock_claude.diagnose_failure.return_value = diagnosis
        mock_claude.generate_fix.return_value = "fixed content"
        mock_claude_factory.return_value = mock_claude

        mock_slack = MagicMock()
        mock_slack_factory.return_value = mock_slack

        result = await graph.ainvoke(state)

    assert result["error"] == "Low confidence diagnosis — human review required"
    assert result["pr_result"] is None
    assert result["slack_posted"] is True
    mock_slack.post_low_confidence.assert_called_once()
    mock_github.open_pull_request.assert_not_called()
