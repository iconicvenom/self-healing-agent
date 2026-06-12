import json
import re

import anthropic

from agent.prompts import DIAGNOSE_SYSTEM_PROMPT, GENERATE_FIX_SYSTEM_PROMPT
from models.schemas import AgentInput, DiagnosisResult

MODEL = "claude-sonnet-4-6"


class ClaudeService:
    def __init__(self, api_key: str):
        self.client = anthropic.Anthropic(api_key=api_key)

    def diagnose_failure(self, agent_input: AgentInput) -> DiagnosisResult:
        """Send logs + repo context to Claude. Parse structured JSON diagnosis."""
        workflow = agent_input.workflow_run
        job = agent_input.failed_job

        user_message = (
            f"Branch: {workflow.branch}\n"
            f"Commit SHA: {workflow.commit_sha}\n"
            f"Workflow: {workflow.workflow_name}\n"
            f"Failed job: {job.job_name}\n"
            f"Failed steps: {', '.join(job.steps) or 'unknown'}\n\n"
            f"--- CI LOGS ---\n{agent_input.raw_logs}"
        )

        response = self.client.messages.create(
            model=MODEL,
            max_tokens=1024,
            system=DIAGNOSE_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_message}],
        )

        raw_text = response.content[0].text.strip()
        parsed = self._parse_json_response(raw_text)
        return DiagnosisResult(**parsed)

    def generate_fix(
        self,
        diagnosis: DiagnosisResult,
        original_content: str,
        logs: str,
    ) -> str:
        """Return the complete corrected file content."""
        user_message = (
            f"Diagnosis:\n"
            f"- Root cause: {diagnosis.root_cause}\n"
            f"- Affected file: {diagnosis.affected_file}\n"
            f"- Fix description: {diagnosis.fix_description}\n"
            f"- Confidence: {diagnosis.confidence}\n\n"
            f"--- CURRENT FILE CONTENT ---\n{original_content}\n\n"
            f"--- ERROR LOGS ---\n{logs}"
        )

        response = self.client.messages.create(
            model=MODEL,
            max_tokens=4096,
            system=GENERATE_FIX_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_message}],
        )

        return self._strip_code_fences(response.content[0].text)

    @staticmethod
    def _parse_json_response(raw_text: str) -> dict:
        text = raw_text.strip()
        fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text)
        if fence_match:
            text = fence_match.group(1).strip()
        return json.loads(text)

    @staticmethod
    def _strip_code_fences(text: str) -> str:
        stripped = text.strip()
        fence_match = re.match(r"```[\w]*\n([\s\S]*?)\n```$", stripped)
        if fence_match:
            return fence_match.group(1)
        return stripped
