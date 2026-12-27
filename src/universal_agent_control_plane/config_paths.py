"""Optional local path overrides shared by UACP entry points."""

import os
from pathlib import Path


def configured_path(name: str, default: Path) -> Path:
    value = os.environ.get(name)
    if value is None or not value.strip():
        return default
    return Path(value)
