from typing import Optional, TypedDict

from models.schemas import AgentInput, DiagnosisResult, PRResult


class AgentState(TypedDict):
    input: AgentInput
    diagnosis: Optional[DiagnosisResult]
    original_file_content: Optional[str]
    fixed_file_content: Optional[str]
    pr_result: Optional[PRResult]
    slack_posted: bool
    error: Optional[str]
    steps_completed: list[str]
