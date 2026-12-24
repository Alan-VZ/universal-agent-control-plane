from pathlib import Path

import pytest

from universal_agent_control_plane.config_paths import configured_path


@pytest.mark.parametrize("name,folder", [("UACP_DATA_DIR", ".data"), ("UACP_REGISTRY_ROOT", "registry")])
@pytest.mark.parametrize("value", [None, "", "   ", "\t", "my folder", " registry", "."])
def test_optional_paths(monkeypatch, name, folder, value):
    default = Path("project") / folder
    if value is None:
        monkeypatch.delenv(name, raising=False)
    else:
        monkeypatch.setenv(name, value)
    expected = default if value in (None, "", "   ", "\t") else Path(value)
    assert configured_path(name, default) == expected
