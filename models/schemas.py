from pydantic import BaseModel


class WorkflowRun(BaseModel):
    run_id: int
    workflow_name: str
    branch: str
    commit_sha: str
    html_url: str
    conclusion: str


class FailedJob(BaseModel):
    job_id: int
    job_name: str
    steps: list[str]


class AgentInput(BaseModel):
    workflow_run: WorkflowRun
    failed_job: FailedJob
    raw_logs: str


class DiagnosisResult(BaseModel):
    root_cause: str
    affected_file: str
    fix_description: str
    confidence: float


class PRResult(BaseModel):
    pr_url: str
    pr_number: int
    branch_name: str
    diff_summary: str
