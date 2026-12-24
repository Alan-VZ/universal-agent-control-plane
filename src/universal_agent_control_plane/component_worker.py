from __future__ import annotations

import json
import sys

from .component_lifecycle import GENERATED_LIFECYCLE_DISABLED


def main() -> None:
    """Refuse before reading input or importing any generated runner."""
    response = {
        "protocolVersion": 1,
        "activationId": None,
        "success": False,
        "error": GENERATED_LIFECYCLE_DISABLED,
    }
    sys.stdout.write(json.dumps(response, ensure_ascii=True))
    raise SystemExit(1)


if __name__ == "__main__":
    main()
