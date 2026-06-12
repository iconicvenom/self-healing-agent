import httpx

from models.schemas import DiagnosisResult, PRResult


class SlackService:
    def __init__(self, webhook_url: str):
        self.webhook_url = webhook_url

    def post_summary(
        self,
        workflow_name: str,
        branch: str,
        diagnosis: DiagnosisResult,
        pr_result: PRResult,
        commit_sha: str = "",
    ) -> None:
        """Post a Block Kit message to Slack."""
        blocks = [
            {
                "type": "header",
                "text": {
                    "type": "plain_text",
                    "text": f"🔧 Self-Healed: {workflow_name}",
                },
            },
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*Root Cause:*\n{diagnosis.root_cause}",
                },
            },
            {
                "type": "section",
                "fields": [
                    {
                        "type": "mrkdwn",
                        "text": f"*File Fixed:*\n`{diagnosis.affected_file}`",
                    },
                    {
                        "type": "mrkdwn",
                        "text": f"*Fix:*\n{diagnosis.fix_description}",
                    },
                ],
            },
            {
                "type": "actions",
                "elements": [
                    {
                        "type": "button",
                        "text": {"type": "plain_text", "text": "View Pull Request"},
                        "url": pr_result.pr_url,
                        "style": "primary",
                    }
                ],
            },
            {
                "type": "context",
                "elements": [
                    {
                        "type": "mrkdwn",
                        "text": (
                            f"Confidence: {diagnosis.confidence:.0%} | "
                            f"Branch: `{branch}`"
                            + (f" | Commit: `{commit_sha[:7]}`" if commit_sha else "")
                        ),
                    }
                ],
            },
        ]

        response = httpx.post(
            self.webhook_url,
            json={"blocks": blocks},
            timeout=30.0,
        )
        response.raise_for_status()

    def post_low_confidence(
        self,
        workflow_name: str,
        branch: str,
        diagnosis: DiagnosisResult,
        run_url: str,
    ) -> None:
        """Notify Slack when diagnosis confidence is too low for auto-fix."""
        blocks = [
            {
                "type": "header",
                "text": {
                    "type": "plain_text",
                    "text": f"⚠️ Manual Fix Needed: {workflow_name}",
                },
            },
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": (
                        "Diagnosis confidence too low — manual fix needed.\n"
                        f"*Root Cause:* {diagnosis.root_cause}"
                    ),
                },
            },
            {
                "type": "context",
                "elements": [
                    {
                        "type": "mrkdwn",
                        "text": (
                            f"Confidence: {diagnosis.confidence:.0%} | "
                            f"Branch: `{branch}` | <{run_url}|View failed run>"
                        ),
                    }
                ],
            },
        ]

        response = httpx.post(
            self.webhook_url,
            json={"blocks": blocks},
            timeout=30.0,
        )
        response.raise_for_status()
