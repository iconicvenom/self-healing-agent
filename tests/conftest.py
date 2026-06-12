import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

os.environ.setdefault("GITHUB_TOKEN", "test-github-token")
os.environ.setdefault("GITHUB_REPO", "testorg/testrepo")
os.environ.setdefault("ANTHROPIC_API_KEY", "sk-ant-test-key")
os.environ.setdefault("SLACK_WEBHOOK_URL", "https://hooks.slack.com/services/TEST/TEST/TEST")
os.environ.setdefault("WEBHOOK_SECRET", "test-webhook-secret")
os.environ.setdefault("BASE_BRANCH", "main")


@pytest.fixture
def sample_log() -> str:
    fixture_path = Path(__file__).parent / "fixtures" / "sample_log.txt"
    return fixture_path.read_text()


@pytest.fixture
def sample_webhook() -> dict:
    import json

    fixture_path = Path(__file__).parent / "fixtures" / "sample_webhook.json"
    return json.loads(fixture_path.read_text())
