"""The hermes_sdk of the engine the machines run, for tests outside a machine. Not on PyPI: it comes from the Hermes repository, at a fixed tag."""
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

TAG = "v1.1.2"


def folder() -> str:
    """Folder to put on PYTHONPATH. HERMES_SDK=<folder> uses another copy."""
    if os.environ.get("HERMES_SDK"):
        return os.environ["HERMES_SDK"]
    base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "grana-bot-sdk"
    d = base / f"hermes-{TAG}"
    if not (d / "hermes_sdk" / "__init__.py").is_file():
        base.mkdir(parents=True, exist_ok=True)
        tmp = tempfile.mkdtemp(dir=base)
        try:
            subprocess.run(["git", "clone", "-q", "--depth", "1", "--branch", TAG, "--filter=blob:none", "--sparse", "-c", "advice.detachedHead=false",
                            "https://github.com/NousResearch/hermes-agent", tmp + "/h"], check=True)
            subprocess.run(["git", "-C", tmp + "/h", "sparse-checkout", "set", "--no-cone", "/hermes_sdk/"], check=True)
            shutil.rmtree(d, ignore_errors=True)
            os.replace(tmp + "/h", d)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    return str(d)
