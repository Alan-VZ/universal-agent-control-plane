import hashlib
import json
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from scripts import check_local_beta as beta
from scripts.windows_acceptance.project_lock import build_lock
from universal_agent_control_plane import component_lifecycle as lifecycle


@pytest.mark.skipif(sys.version_info < (3, 11), reason="Windows wheel builder uses Python 3.12")
def test_project_lock(tmp_path):
    project = tmp_path / "pyproject.toml"
    project.write_text('[project]\nversion="0.2.0b1"')
    wheel = tmp_path / "universal_agent_control_plane-0.2.0b1-py3-none-any.whl"
    lock = tmp_path / "project.lock"
    with ZipFile(wheel, "w") as z:
        z.writestr("project.dist-info/METADATA", "Name: universal-agent-control-plane\nVersion: 0.2.0b1\n")
    build_lock(tmp_path, project, lock)
    assert lock.read_text().strip() == (
        "universal-agent-control-plane==0.2.0b1 --hash=sha256:" + hashlib.sha256(wheel.read_bytes()).hexdigest()
    )
    project.write_text('[project]\nversion="0.1.0"')
    with pytest.raises(ValueError):
        build_lock(tmp_path, project, lock)
    (tmp_path / "universal_agent_control_plane-other.whl").touch()
    with pytest.raises(ValueError):
        build_lock(tmp_path, project, lock)


@pytest.mark.parametrize("failure", [None, TimeoutError, RuntimeError])
def test_beta_outcome(tmp_path, monkeypatch, failure):
    folder = tmp_path / "check"
    folder.mkdir()
    monkeypatch.setattr(beta.tempfile, "mkdtemp", lambda **kw: str(folder))

    async def check(directory):
        (Path(directory) / "state.db").touch()
        if failure:
            raise failure("private")

    monkeypatch.setattr(beta, "check", check)
    if failure:
        with pytest.raises(failure):
            beta.main()
        assert (folder / "state.db").exists()
        assert json.loads((folder / "failure.json").read_text()) == {
            "error": failure.__name__, "timeout_seconds": 120
        }
    else:
        beta.main()
        assert not folder.exists()


def submit(store, source):
    return store.create_candidate(
        name="probe", component_type="runner", source_revision="test", source_path=source,
        environment_identity={}, requested_capabilities={}, runner_module="runner.py",
        runner_function="run",
    )


def test_link_rejected_without_copy(tmp_path, monkeypatch):
    store = lifecycle.ComponentLifecycleStore(tmp_path / "data")
    source = tmp_path / "src"
    source.mkdir()
    outside = tmp_path / "other"
    outside.write_text("outside")
    try:
        (source / "alias").symlink_to(outside)
    except OSError:
        pytest.skip("symlink unavailable")
    monkeypatch.setattr(lifecycle.shutil, "copyfileobj", lambda *a: pytest.fail("read outside"))
    with pytest.raises(lifecycle.LifecycleError, match="symlink"):
        submit(store, source)
    assert not list(store.quarantine_root.iterdir())


def test_reparse_rejected():
    entry = SimpleNamespace(lstat=lambda: SimpleNamespace(st_mode=0o040755, st_file_attributes=1024))
    with pytest.raises(lifecycle.LifecycleError, match="reparse"):
        lifecycle._checked_entry(entry)


@pytest.mark.parametrize("stage", ["copy", "digest", "insert", "cleanup"])
def test_failed_staging(tmp_path, monkeypatch, caplog, stage):
    store = lifecycle.ComponentLifecycleStore(tmp_path / "data")
    source = tmp_path / "src"
    source.mkdir()
    (source / "runner.py").write_text("pass")
    prior = store.quarantine_root / "prior"
    prior.mkdir()

    def fail(*args):
        raise sqlite3.Error("original")

    if stage == "insert":
        monkeypatch.setattr(store, "_connect", fail)
    elif stage == "copy":
        monkeypatch.setattr(lifecycle.shutil, "copyfileobj", fail)
    else:
        monkeypatch.setattr(lifecycle, "inventory_digest", fail)
    if stage == "cleanup":
        monkeypatch.setattr(lifecycle.shutil, "rmtree", lambda p: (_ for _ in ()).throw(OSError()))
    with pytest.raises(sqlite3.Error, match="original"):
        submit(store, source)
    extras = set(store.quarantine_root.iterdir()) - {prior}
    assert prior.is_dir()
    if stage == "cleanup":
        assert len(extras) == 1 and extras.pop().name in caplog.text and "retained" in caplog.text
    else:
        assert not extras and "cleanup=removed" in caplog.text
