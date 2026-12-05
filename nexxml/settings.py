"""Preferências locais do NexXML (pasta e tempos). Nunca guarda segredos."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path


def config_path() -> Path:
    base = os.environ.get("APPDATA") or os.path.join(Path.home(), ".config")
    return Path(base) / "NexXML" / "config.json"


@dataclass
class Settings:
    output_dir: str = ""
    normal_wait_seconds: int = 40
    ip_wait_seconds: int = 60
    query_retries: int = 3
    browser: str = "auto"

    @classmethod
    def load(cls, path: Path | None = None) -> "Settings":
        path = path or config_path()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        if not isinstance(data, dict):
            return cls()
        defaults = cls()
        result = cls()
        for name, default in asdict(defaults).items():
            value = data.get(name, default)
            if isinstance(default, int) and isinstance(value, int) and not isinstance(value, bool):
                setattr(result, name, value)
            elif isinstance(default, str) and isinstance(value, str):
                setattr(result, name, value[:500])
        return result

    def save(self, path: Path | None = None) -> None:
        path = path or config_path()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix(".tmp")
            temporary.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(temporary, path)
        except OSError:
            pass
