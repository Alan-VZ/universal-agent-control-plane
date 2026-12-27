"""Build a hash-locked requirement for the single local project wheel (Python 3.12)."""

import hashlib
import re
import sys
from email.parser import BytesParser
from pathlib import Path
from zipfile import ZipFile


def build_lock(directory: Path, project: Path, manifest: Path) -> None:
    import tomllib

    wheel, = directory.glob("universal_agent_control_plane-*.whl")
    expected = tomllib.loads(project.read_text(encoding="utf-8"))["project"]["version"]
    with wheel.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
        with ZipFile(stream) as archive:
            metadata, = [n for n in archive.namelist() if n.endswith(".dist-info/METADATA")]
            headers = BytesParser().parsebytes(archive.read(metadata), headersonly=True)
    version = headers["Version"]
    if (headers.get_all("Version") != [expected]
            or headers.get_all("Name") != ["universal-agent-control-plane"]
            or not re.fullmatch(r"[0-9][0-9A-Za-z.+!_]*", version)
            or wheel.name.split("-")[1] != version):
        raise ValueError("Project wheel metadata or filename mismatch")
    manifest.write_text(
        f"universal-agent-control-plane=={version} --hash=sha256:{digest}\n", encoding="ascii"
    )


if __name__ == "__main__":
    build_lock(*map(Path, sys.argv[1:]))
