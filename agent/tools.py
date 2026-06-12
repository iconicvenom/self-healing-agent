import os
import re

from agent.state import AgentState
from config import settings
from services.claude_service import ClaudeService
from services.github_service import GitHubService
from services.slack_service import SlackService


def _file_slug(file_path: str) -> str:
    """Filename without extension, lowercased, slashes replaced with hyphens."""
    base = os.path.splitext(file_path)[0]
    slug = base.lower().replace("/", "-").replace("\\", "-")
    slug = re.sub(r"[^a-z0-9\-]", "-", slug)
    return re.sub(r"-+", "-", slug).strip("-")


def _github() -> GitHubService:
    return GitHubService(settings.GITHUB_TOKEN, settings.GITHUB_REPO)


def _claude() -> ClaudeService:
    return ClaudeService(settings.ANTHROPIC_API_KEY)


def _slack() -> SlackService:
    return SlackService(settings.SLACK_WEBHOOK_URL)


async def fetch_logs_tool(state: AgentState) -> dict:
    """Fetch raw CI logs for the failed run."""
    try:
        github = _github()
        run_id = state["input"].workflow_run.run_id
        raw_logs = github.get_workflow_run_logs(run_id)
        updated_input = state["input"].model_copy(update={"raw_logs": raw_logs})
        return {
            "input": updated_input,
            "steps_completed": state["steps_completed"] + ["fetch_logs"],
        }
    except Exception as exc:
        return {"error": str(exc)}


async def diagnose_failure_tool(state: AgentState) -> dict:
    """Call ClaudeService.diagnose_failure."""
    try:
        claude = _claude()
        diagnosis = claude.diagnose_failure(state["input"])
        return {
            "diagnosis": diagnosis,
            "steps_completed": state["steps_completed"] + ["diagnose"],
        }
    except Exception as exc:
        return {"error": str(exc)}


async def fetch_file_tool(state: AgentState) -> dict:
    """Fetch the affected file from GitHub."""
    try:
        diagnosis = state["diagnosis"]
        if not diagnosis:
            return {"error": "No diagnosis available"}

        github = _github()
        ref = state["input"].workflow_run.commit_sha
        content, _sha = github.get_file_content(diagnosis.affected_file, ref)
        return {
            "original_file_content": content,
            "steps_completed": state["steps_completed"] + ["fetch_file"],
        }
    except Exception as exc:
        return {"error": str(exc)}


async def generate_fix_tool(state: AgentState) -> dict:
    """Call ClaudeService.generate_fix."""
    try:
        diagnosis = state["diagnosis"]
        original = state["original_file_content"]
        if not diagnosis or original is None:
            return {"error": "Missing diagnosis or original file content"}

        claude = _claude()
        fixed = claude.generate_fix(diagnosis, original, state["input"].raw_logs)
        return {
            "fixed_file_content": fixed,
            "steps_completed": state["steps_completed"] + ["generate_fix"],
        }
    except Exception as exc:
        return {"error": str(exc)}


async def open_pr_tool(state: AgentState) -> dict:
    """Create branch, commit fix, and open a PR."""
    try:
        diagnosis = state["diagnosis"]
        fixed = state["fixed_file_content"]
        workflow = state["input"].workflow_run

        if not diagnosis or fixed is None:
            return {"error": "Missing diagnosis or fixed file content"}

        if diagnosis.confidence < 0.6:
            slack = _slack()
            slack.post_low_confidence(
                workflow_name=workflow.workflow_name,
                branch=workflow.branch,
                diagnosis=diagnosis,
                run_url=workflow.html_url,
            )
            return {
                "error": "Low confidence diagnosis — human review required",
                "slack_posted": True,
            }

        github = _github()
        run_id = workflow.run_id
        file_slug = _file_slug(diagnosis.affected_file)
        branch_name = f"auto-fix/{run_id}/{file_slug}"

        github.create_branch(branch_name, workflow.commit_sha)
        original, file_sha = github.get_file_content(
            diagnosis.affected_file, workflow.commit_sha
        )

        commit_message = (
            f"[Auto-Fix] {workflow.workflow_name}: {diagnosis.fix_description[:72]}"
        )
        github.update_file(
            path=diagnosis.affected_file,
            content=fixed,
            sha=file_sha,
            branch=branch_name,
            commit_message=commit_message,
        )

        pr_title = (
            f"[Auto-Fix] {workflow.workflow_name}: {diagnosis.fix_description[:72]}"
        )
        pr_body = (
            f"## Root Cause\n{diagnosis.root_cause}\n\n"
            f"## Confidence\n{diagnosis.confidence:.0%}\n\n"
            f"## Failed Run\n{workflow.html_url}\n\n"
            f"> ⚠️ This PR was opened automatically by the Self-Healing CI/CD Agent. "
            f"Review before merging."
        )

        pr_result = github.open_pull_request(
            title=pr_title,
            body=pr_body,
            head_branch=branch_name,
            base_branch=settings.BASE_BRANCH,
        )

        return {
            "pr_result": pr_result,
            "steps_completed": state["steps_completed"] + ["open_pr"],
        }
    except Exception as exc:
        return {"error": str(exc)}


async def post_slack_tool(state: AgentState) -> dict:
    """Post the Slack summary."""
    try:
        diagnosis = state["diagnosis"]
        pr_result = state["pr_result"]
        workflow = state["input"].workflow_run

        if not diagnosis or not pr_result:
            return {"error": "Missing diagnosis or PR result"}

        slack = _slack()
        slack.post_summary(
            workflow_name=workflow.workflow_name,
            branch=workflow.branch,
            diagnosis=diagnosis,
            pr_result=pr_result,
            commit_sha=workflow.commit_sha,
        )
        return {
            "slack_posted": True,
            "steps_completed": state["steps_completed"] + ["post_slack"],
        }
    except Exception as exc:
        return {"error": str(exc)}
