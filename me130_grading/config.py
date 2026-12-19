"""Configuration for the ME-130 grading toolkit.

Nothing in this module is Colab-specific.  Paths live in a JSON file next to
the repository (or in the location passed with ``--config``) so the same code
can run on any instructor's machine without editing source files.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any


DEFAULT_CONFIG_FILENAME = "config.json"


@dataclass
class Config:
    """User-editable settings.

    The first four fields are paths.  Everything else controls how the
    pipeline behaves; the defaults are the ones used for the Fall 2026 ME-130
    final-project run.
    """

    submissions_zip: str = ""
    cad_root: str = ""
    export_dir: str = ""
    batch_dir: str = ""

    batch_size: int = 6
    min_parts: int = 6
    min_drawings: int = 7
    min_assemblies: int = 1
    min_good_bytes: int = 4096

    assignment_name: str = "Final Project"
    points_possible: float = 100.0

    def resolve(self, value: str) -> Path:
        """Expand ``~`` and environment variables and return an absolute path."""
        import os

        expanded = os.path.expandvars(os.path.expanduser(value))
        return Path(expanded).expanduser().resolve()

    @property
    def zip_path(self) -> Path:
        return self.resolve(self.submissions_zip)

    @property
    def cad_path(self) -> Path:
        return self.resolve(self.cad_root)

    @property
    def export_path(self) -> Path:
        return self.resolve(self.export_dir)

    @property
    def batch_path(self) -> Path:
        return self.resolve(self.batch_dir)

    def require_paths(self) -> None:
        missing = [
            name
            for name, value in (
                ("submissions_zip", self.submissions_zip),
                ("cad_root", self.cad_root),
                ("export_dir", self.export_dir),
                ("batch_dir", self.batch_dir),
            )
            if not value.strip()
        ]
        if missing:
            raise ValueError(
                "Set these paths first: " + ", ".join(missing)
            )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Config":
        allowed = {f.name for f in fields(cls)}
        clean = {k: v for k, v in data.items() if k in allowed}
        cfg = cls(**clean)
        cfg.batch_size = max(1, int(cfg.batch_size))
        cfg.min_parts = int(cfg.min_parts)
        cfg.min_drawings = int(cfg.min_drawings)
        cfg.min_assemblies = int(cfg.min_assemblies)
        cfg.min_good_bytes = max(0, int(cfg.min_good_bytes))
        cfg.points_possible = float(cfg.points_possible)
        cfg.assignment_name = str(cfg.assignment_name or "Final Project").strip()
        return cfg

    @classmethod
    def load(cls, path: str | Path) -> "Config":
        config_path = Path(path)
        if not config_path.exists():
            return cls()
        with config_path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
        if not isinstance(data, dict):
            raise ValueError(f"{config_path} must contain a JSON object")
        return cls.from_dict(data)

    def save(self, path: str | Path) -> None:
        config_path = Path(path)
        config_path.parent.mkdir(parents=True, exist_ok=True)
        with config_path.open("w", encoding="utf-8") as handle:
            json.dump(self.to_dict(), handle, indent=2, ensure_ascii=False)
            handle.write("\n")
