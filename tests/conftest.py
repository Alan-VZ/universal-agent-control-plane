"""Local development must use the primary checkout's isolated interpreter."""
import os
from pathlib import Path
import sys

import pytest


def pytest_configure(config):
    if os.environ.get("GITHUB_ACTIONS") == "true":
        return  # Hosted CI provisions its own version matrix.
    root = Path(__file__).resolve().parents[1]
    if Path(sys.prefix).resolve() != root / ".venv" or not sys.flags.isolated:
        raise pytest.UsageError("Use the project launcher in docs/ENVIRONMENT.md")
    from scripts.project import preflight
    try:
        preflight()
        if "UACP_TEST_STATE" in os.environ:
            os.environ["UACP_DATA_DIR"] = os.environ["UACP_TEST_STATE"]
    except (OSError, ValueError, TypeError, KeyError, ImportError) as exc:
        raise pytest.UsageError(f"Environment refused: {exc}") from None
