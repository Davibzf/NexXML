"""Estado retomável do lote e trava da pasta de saída.

O estado fica em ``status_nexxml.json`` na pasta dos XMLs e guarda só a
chave, a situação, o arquivo e a mensagem. Nunca guarda certificado, PIN,
cookie ou sessão do navegador.

O caminho de arquivo gravado no estado é tratado como dado não confiável:
só é aceito se for um dos nomes que o próprio NexXML gera para aquela chave
e se, depois de seguir links simbólicos, continuar dentro da pasta de saída.
"""

from __future__ import annotations

import contextlib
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

PRIVATE_DIR_MODE = 0o700
PRIVATE_FILE_MODE = 0o600


class OutputError(RuntimeError):
    """Problema com a pasta de saída, com mensagem para o usuário."""


def is_key_text(value: str) -> bool:
    """44 dígitos ASCII. Não confere o dígito verificador, só o formato."""
    return len(value) == 44 and value.isascii() and value.isdigit()


def expected_files(key: str) -> tuple[str, ...]:
    """Nomes relativos que o NexXML grava para a chave, do atual ao da versão anterior."""
    return (f"20{key[2:4]}-{key[4:6]}/{key}-nfce.xml", f"xmlDfe-{key}.xml")


def is_inside(output_dir: Path, path: Path) -> bool:
    """Confere, já seguindo links simbólicos, se o caminho fica dentro da pasta de saída."""
    try:
        return path.resolve().is_relative_to(output_dir.resolve())
    except (OSError, RuntimeError):
        return False


def confined_file(output_dir: Path, relative: str, key: str) -> Path:
    """Caminho seguro para o arquivo registrado no estado, ou ``OutputError``.

    Aceita só os nomes esperados para a chave, sem caminho absoluto, sem ``..``
    e sem link simbólico que leve para fora da pasta de saída.
    """
    if not is_key_text(key):
        raise OutputError("Chave inválida no status do lote.")
    normalized = str(relative or "").replace("\\", "/")
    if normalized not in expected_files(key):
        raise OutputError("O status aponta para um arquivo fora do padrão do NexXML; ele foi ignorado.")
    path = output_dir / normalized
    if not is_inside(output_dir, path):
        raise OutputError("O arquivo registrado leva para fora da pasta de saída; ele foi ignorado.")
    return path


def restrict_permissions(path: Path, mode: int = PRIVATE_FILE_MODE) -> None:
    """Deixa o arquivo ou pasta acessível só ao usuário, onde o sistema permite.

    No Windows as permissões vêm das ACLs da pasta (o perfil do usuário já é
    privado); ``chmod`` lá só mexe no atributo de somente leitura, então não é usado.
    """
    if os.name == "nt":
        return
    with contextlib.suppress(OSError):
        os.chmod(path, mode)


def make_private_dir(path: Path) -> None:
    """Cria a pasta, se faltar, só com acesso do usuário. Pasta que já existia não é alterada."""
    if path.is_dir():
        return
    path.mkdir(parents=True, exist_ok=True, mode=PRIVATE_DIR_MODE)
    restrict_permissions(path, PRIVATE_DIR_MODE)


def validate_output_directory(path: Path | str | None) -> Path:
    if path is None or not str(path).strip():
        raise OutputError("Selecione uma pasta para salvar os XMLs.")
    directory = Path(path).expanduser()
    if directory.exists() and not directory.is_dir():
        raise OutputError("O destino informado é um arquivo. Selecione uma pasta para os XMLs.")
    try:
        make_private_dir(directory)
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
        if source.is_symlink():
            # Status é sempre arquivo comum; um link é ignorado e substituído na próxima gravação.
            return {}
        try:
            data = json.loads(source.read_text(encoding="utf-8"))
            raw_items = data["items"]
            if not isinstance(raw_items, dict):
                raise ValueError("estrutura inválida")
        except (OSError, ValueError, KeyError, TypeError):
            backup = source.with_name(f"{source.stem}_corrompido_{datetime.now():%Y%m%d_%H%M%S}.json")
            try:
                source.replace(backup)
                restrict_permissions(backup)
                self.recovered_from = backup
            except OSError:
                pass
            return {}
        return {str(key): ItemState.from_json(value) for key, value in raw_items.items() if is_key_text(str(key))}

    def _write(self) -> None:
        payload = {
            "app": "NexXML",
            "version": STATE_VERSION,
            "updated_at": now_text(),
            "items": {key: item.to_json() for key, item in sorted(self.items.items())},
        }
        temporary = self.path.with_name(f"{self.path.name}.{os.getpid()}.tmp")
        temporary.unlink(missing_ok=True)
        # O_EXCL não segue link plantado no lugar do temporário; 0o600 vale onde o sistema respeita.
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
        descriptor = os.open(temporary, flags, PRIVATE_FILE_MODE)
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"))
        restrict_permissions(temporary)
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
        flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
        try:
            handle = os.fdopen(os.open(self.path, flags, PRIVATE_FILE_MODE), "a+b")
        except OSError as exc:
            raise OutputError("Não foi possível criar a trava do lote nesta pasta.") from exc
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
