import io
import zipfile

import requests
from github import Github

from models.schemas import FailedJob, PRResult


class GitHubService:
    def __init__(self, token: str, repo_name: str):
        self._gh = Github(token)
        self._repo = self._gh.get_repo(repo_name)
        self._token = token

    def get_workflow_run_logs(self, run_id: int) -> str:
        """Download + decode the zipped log archive. Return plaintext."""
        run = self._repo.get_workflow_run(run_id)
        url = run.logs_url
        response = requests.get(
            url,
            headers={"Authorization": f"token {self._token}"},
            allow_redirects=True,
            timeout=60,
        )
        response.raise_for_status()

        log_parts: list[str] = []
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            for name in sorted(archive.namelist()):
                if name.endswith(".txt"):
                    log_parts.append(archive.read(name).decode("utf-8", errors="replace"))

        return "\n".join(log_parts)

    def get_failed_jobs(self, run_id: int) -> list[FailedJob]:
        """Return list of jobs with conclusion == 'failure'."""
        run = self._repo.get_workflow_run(run_id)
        failed_jobs: list[FailedJob] = []

        for job in run.jobs():
            if job.conclusion != "failure":
                continue

            failed_steps = [
                step.name
                for step in job.steps
                if step.conclusion == "failure"
            ]
            failed_jobs.append(
                FailedJob(
                    job_id=job.id,
                    job_name=job.name,
                    steps=failed_steps,
                )
            )

        return failed_jobs

    def get_file_content(self, path: str, ref: str) -> tuple[str, str]:
        """Return (decoded_content, file_sha). ref = branch or commit SHA."""
        content_file = self._repo.get_contents(path, ref=ref)
        if isinstance(content_file, list):
            raise ValueError(f"Path {path} is a directory, not a file")
        decoded = content_file.decoded_content.decode("utf-8")
        return decoded, content_file.sha

    def create_branch(self, new_branch: str, from_sha: str) -> None:
        """Create a new branch at the given commit SHA."""
        ref = f"refs/heads/{new_branch}"
        self._repo.create_git_ref(ref=ref, sha=from_sha)

    def update_file(
        self,
        path: str,
        content: str,
        sha: str,
        branch: str,
        commit_message: str,
    ) -> None:
        """Commit updated file content to a branch."""
        self._repo.update_file(
            path=path,
            message=commit_message,
            content=content,
            sha=sha,
            branch=branch,
        )

    def open_pull_request(
        self,
        title: str,
        body: str,
        head_branch: str,
        base_branch: str,
    ) -> PRResult:
        """Open a PR and return PRResult."""
        pr = self._repo.create_pull(
            title=title,
            body=body,
            head=head_branch,
            base=base_branch,
        )
        return PRResult(
            pr_url=pr.html_url,
            pr_number=pr.number,
            branch_name=head_branch,
            diff_summary=pr.title,
        )
