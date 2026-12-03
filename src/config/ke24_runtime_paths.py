"""Opt-in project-local runtime; legacy paths remain the default."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def runtime_root():
    if os.getenv("KE24_LOCAL_RUNTIME") == "1":
        return ROOT / "runtime"
    return Path.home() / "AppData/Local/KE24"


def local_default(relative):
    return str(runtime_root() / relative) if os.getenv("KE24_LOCAL_RUNTIME") == "1" else None


def resolve_path(value, root=ROOT):
    path = Path(os.path.expandvars(str(value))).expanduser()
    return (root / path).resolve()


def forbidden_private_path(path, root):
    root = root.resolve()
    # Only the explicitly enabled, Git-ignored runtime is permitted.
    return path.is_relative_to(root) and not (
        os.getenv("KE24_LOCAL_RUNTIME") == "1"
        and path.is_relative_to(root / "runtime")
    )
