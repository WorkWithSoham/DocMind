import hashlib
import json
from collections.abc import Callable
from pathlib import Path

import pytest
from fpdf import FPDF

from ingestion_worker.settings import Settings

CONTRACT = Path(__file__).resolve().parents[2] / "docs" / "events" / "document.uploaded.json"


@pytest.fixture
def uploaded_event() -> dict:
    """The example from the shared event contract: the same file api-service is held to."""
    return dict(json.loads(CONTRACT.read_text())["examples"][0])


@pytest.fixture
def storage_root(tmp_path: Path) -> Path:
    root = tmp_path / "files"
    root.mkdir()
    return root


@pytest.fixture
def settings(storage_root: Path) -> Settings:
    return Settings(rabbitmq_user="test", rabbitmq_password="test", file_storage_path=storage_root)


@pytest.fixture
def make_pdf(storage_root: Path) -> Callable[..., Path]:
    """Writes a real PDF with one page per entry; an empty string makes a page with no text."""

    def _make(pages: list[str], name: str = "doc.pdf") -> Path:
        pdf = FPDF()
        pdf.set_font("Helvetica", size=12)
        for text in pages:
            pdf.add_page()
            if text:
                pdf.multi_cell(0, 10, text)
        path = storage_root / name
        pdf.output(str(path))
        return path

    return _make


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def event_for(uploaded_event: dict) -> Callable[[Path], dict]:
    """A contract-valid event pointing at a real file, with its real hash."""

    def _event(path: Path) -> dict:
        return uploaded_event | {"storage_uri": path.as_uri(), "sha256": sha256_of(path)}

    return _event
