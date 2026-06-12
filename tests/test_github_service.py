import io
import zipfile
from unittest.mock import MagicMock, patch

import pytest

from models.schemas import FailedJob
from services.github_service import GitHubService


def _make_zip_log(content: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("0_test job.txt", content)
    return buffer.getvalue()


@pytest.fixture
def github_service():
    with patch("services.github_service.Github") as mock_gh_class:
        mock_gh = MagicMock()
        mock_repo = MagicMock()
        mock_gh.get_repo.return_value = mock_repo
        mock_gh_class.return_value = mock_gh

        service = GitHubService(token="test-token", repo_name="testorg/testrepo")
        service._repo = mock_repo
        yield service, mock_repo


def test_get_workflow_run_logs(github_service):
    service, mock_repo = github_service
    log_text = "FAILED tests/test_users.py - ModuleNotFoundError"

    mock_run = MagicMock()
    mock_run.logs_url = "https://api.github.com/repos/testorg/testrepo/actions/runs/1/logs"
    mock_repo.get_workflow_run.return_value = mock_run

    zip_bytes = _make_zip_log(log_text)

    with patch("services.github_service.requests.get") as mock_get:
        mock_response = MagicMock()
        mock_response.content = zip_bytes
        mock_response.raise_for_status = MagicMock()
        mock_get.return_value = mock_response

        result = service.get_workflow_run_logs(1)

    assert log_text in result
    mock_get.assert_called_once()


def test_get_failed_jobs(github_service):
    service, mock_repo = github_service

    mock_run = MagicMock()
    mock_job = MagicMock()
    mock_job.id = 100
    mock_job.name = "test"
    mock_job.conclusion = "failure"

    failed_step = MagicMock()
    failed_step.name = "Run pytest"
    failed_step.conclusion = "failure"

    passed_step = MagicMock()
    passed_step.name = "Checkout"
    passed_step.conclusion = "success"

    mock_job.steps = [passed_step, failed_step]
    mock_run.jobs.return_value = [mock_job]
    mock_repo.get_workflow_run.return_value = mock_run

    result = service.get_failed_jobs(1)

    assert len(result) == 1
    assert isinstance(result[0], FailedJob)
    assert result[0].job_name == "test"
    assert result[0].steps == ["Run pytest"]


def test_get_file_content(github_service):
    service, mock_repo = github_service

    mock_content = MagicMock()
    mock_content.decoded_content = b"print('hello')\n"
    mock_content.sha = "abc123"
    mock_repo.get_contents.return_value = mock_content

    content, sha = service.get_file_content("app/main.py", "main")

    assert content == "print('hello')\n"
    assert sha == "abc123"


def test_open_pull_request(github_service):
    service, mock_repo = github_service

    mock_pr = MagicMock()
    mock_pr.html_url = "https://github.com/testorg/testrepo/pull/7"
    mock_pr.number = 7
    mock_pr.title = "[Auto-Fix] CI: Fix import"
    mock_repo.create_pull.return_value = mock_pr

    result = service.open_pull_request(
        title="[Auto-Fix] CI: Fix import",
        body="Auto-generated fix",
        head_branch="auto-fix/1/app-main",
        base_branch="main",
    )

    assert result.pr_number == 7
    assert result.pr_url == "https://github.com/testorg/testrepo/pull/7"
    assert result.branch_name == "auto-fix/1/app-main"
