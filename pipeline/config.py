"""Read config/project.toml, the single home of the plan's Global Constraints."""
import tomllib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = REPO_ROOT / "config" / "project.toml"


def load_config(path=DEFAULT_CONFIG) -> dict:
    """Return the project config; relative paths under [paths] become absolute from the repo root."""
    with open(path, "rb") as fh:
        cfg = tomllib.load(fh)
    cfg["paths"] = {key: str(REPO_ROOT / value) for key, value in cfg["paths"].items()}
    return cfg
