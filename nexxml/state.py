"""Estado retomável do lote e trava da pasta de saída.

O estado fica em ``status_nexxml.json`` na pasta dos XMLs e guarda só a
chave, a situação, o arquivo e a mensagem. Nunca guarda certificado, PIN,
cookie ou sessão do navegador.
"""

from __future__ import annotations

import json
import os
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import IO

STATE_FILE = "status_nexxml.json"
LEGACY_STATE_FILE = "status_download_nfe.json"
LOCK_FILE = ".nexxml.lock"
STATE_VERSION = 2

PENDING = "PENDENTE"
DOWNLOADED = "BAIXADO"
REJECTED = "REJEITADO"
FAILED = "FALHA"
STATUSES = (PENDING, DOWNLOADED, REJECTED, FAILED)


class OutputError(RuntimeError):
    """Problema com a pasta de saída, com mensagem para o usuário."""


def validate_output_directory(path: Path | str | None) -> Path:
    if path is None or not str(path).strip():
        raise OutputError("Selecione uma pasta para salvar os XMLs.")
    directory = Path(path).expanduser()
    if directory.exists() and not directory.is_dir():
        raise OutputError("O destino informado é um arquivo. Selecione uma pasta para os XMLs.")
    try:
        directory.mkdir(parents=True, exist_ok=True)
        probe = directory / f".teste_gravacao_{os.getpid()}.tmp"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
    except OSError as exc:
        raise OutputError(f"Não foi possível gravar na pasta de saída: {exc.strerror or exc}") from exc
    return directory.resolve()


def now_text() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


@dataclass
class ItemState:
    status: str = PENDING
    message: str = ""
    file: str = ""
    updated_at: str = ""

    def to_json(self) -> dict[str, str]:
        return {"status": self.status, "message": self.message, "file": self.file, "updated_at": self.updated_at}

    @classmethod
    def from_json(cls, value: object) -> "ItemState":
        if not isinstance(value, dict):
            return cls()
        status = value.get("status")
        return cls(
            status=status if status in STATUSES else PENDING,
            message=str(value.get("message") or "")[:500],
            file=str(value.get("file") or "")[:260],
            updated_at=str(value.get("updated_at") or "")[:40],
        )


class StateStore:
    def __init__(self, output_dir: Path):
        self.output_dir = output_dir
        self.path = output_dir / STATE_FILE
        self._lock = threading.Lock()
        self.recovered_from: Path | None = None
        self.items: dict[str, ItemState] = self._read()

    def _read(self) -> dict[str, ItemState]:
        source = self.path
        if not source.exists():
            legacy = self.output_dir / LEGACY_STATE_FILE
            if not legacy.exists():
                return {}
            source = legacy
        try:
            data = json.loads(source.read_text(encoding="utf-8"))
            raw_items = data["items"]
            if not isinstance(raw_items, dict):
                raise ValueError("estrutura inválida")
        except (OSError, ValueError, KeyError, TypeError):
            backup = source.with_name(f"{source.stem}_corrompido_{datetime.now():%Y%m%d_%H%M%S}.json")
            try:
                source.replace(backup)
                self.recovered_from = backup
            except OSError:
                pass
            return {}
        return {str(key): ItemState.from_json(value) for key, value in raw_items.items() if len(str(key)) == 44}

    def _write(self) -> None:
        payload = {
            "app": "NexXML",
            "version": STATE_VERSION,
            "updated_at": now_text(),
            "items": {key: item.to_json() for key, item in sorted(self.items.items())},
        }
        temporary = self.path.with_name(f"{self.path.name}.{os.getpid()}.tmp")
        temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporary, self.path)

    def get(self, key: str) -> ItemState:
        with self._lock:
            return self.items.get(key, ItemState())

    def set(self, key: str, status: str, message: str = "", file: str = "") -> None:
        if status not in STATUSES:
            raise ValueError(f"situação desconhecida: {status}")
        with self._lock:
            self.items[key] = ItemState(status=status, message=message[:500], file=file, updated_at=now_text())
            self._write()

    def ensure(self, keys: list[str]) -> None:
        with self._lock:
            changed = False
            for key in keys:
                if key not in self.items:
                    self.items[key] = ItemState(updated_at=now_text())
                    changed = True
            if changed or not self.path.exists():
                self._write()

    def counts(self, keys: list[str]) -> dict[str, int]:
        with self._lock:
            result = {status: 0 for status in STATUSES}
            for key in keys:
                result[self.items.get(key, ItemState()).status] += 1
            return result


class RunLock:
    """Impede dois lotes do NexXML na mesma pasta ao mesmo tempo."""

    def __init__(self, output_dir: Path):
        self.path = output_dir / LOCK_FILE
        self._handle: IO[bytes] | None = None

    def __enter__(self) -> "RunLock":
        handle = open(self.path, "a+b")
        try:
            if os.name == "nt":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            handle.close()
            raise OutputError("Já existe outro lote do NexXML em andamento nesta pasta.") from exc
        self._handle = handle
        return self

    def __exit__(self, *_exc: object) -> None:
        handle, self._handle = self._handle, None
        if handle is None:
            return
        try:
            if os.name == "nt":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()
            try:
                self.path.unlink()
            except OSError:
                pass
