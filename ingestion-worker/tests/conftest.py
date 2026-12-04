import json
from pathlib import Path

import pytest

CONTRACT = Path(__file__).resolve().parents[2] / "docs" / "events" / "document.uploaded.json"


@pytest.fixture
def uploaded_event() -> dict:
    """The example from the shared event contract: the same file api-service is held to."""
    return dict(json.loads(CONTRACT.read_text())["examples"][0])
