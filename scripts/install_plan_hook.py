"""Install the plan hook in this checkout without replacing an existing hook."""

from pathlib import Path
import subprocess

root = Path(__file__).resolve().parents[1]
if not (root / ".git").is_dir():
    raise SystemExit("Use the primary local checkout.")
config = subprocess.run(["git", "config", "--get", "core.hooksPath"], cwd=root)
if config.returncode != 1:
    raise SystemExit("Inspect existing core.hooksPath before installing.")
target = root / ".git/hooks/pre-commit"
data = (root / ".githooks/pre-commit").read_bytes().replace(b"\r\n", b"\n")
if target.is_symlink() or (target.exists() and target.read_bytes() != data):
    raise SystemExit("Existing hook preserved. Integrate the plan check manually.")
if not target.exists():
    target.parent.mkdir(exist_ok=True)
    with target.open("xb") as stream:
        stream.write(data)
target.chmod(0o755)
print("Verified plan hook:", target)
