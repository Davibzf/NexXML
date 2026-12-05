"""Leitura e validação de chaves de acesso de NFC-e.

A chave tem 44 dígitos: cUF(2) AAMM(4) CNPJ(14) modelo(2) série(3)
número(9) tpEmis(1) código(8) DV(1). O dígito verificador é módulo 11.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

KEY_PATTERN = re.compile(r"(?<!\d)\d{44}(?!\d)")
SEPARATORS = re.compile(r"[\s.\-/]+")
NFCE_MODEL = "65"
SUPPORTED_SUFFIXES = (".xlsx", ".xlsm", ".csv", ".txt")
MAX_INPUT_BYTES = 50 * 1024 * 1024


class KeyFileError(ValueError):
    """Erro de leitura da lista de chaves, com mensagem para o usuário."""


@dataclass(frozen=True)
class AccessKey:
    value: str

    @property
    def uf(self) -> str:
        return self.value[0:2]

    @property
    def period(self) -> str:
        """Competência da emissão no formato AAAA-MM."""
        return f"20{self.value[2:4]}-{self.value[4:6]}"

    @property
    def cnpj(self) -> str:
        return self.value[6:20]

    @property
    def model(self) -> str:
        return self.value[20:22]

    @property
    def series(self) -> int:
        return int(self.value[22:25])

    @property
    def number(self) -> int:
        return int(self.value[25:34])


@dataclass
class KeyList:
    keys: list[str] = field(default_factory=list)
    duplicates: int = 0
    invalid_check_digit: list[str] = field(default_factory=list)
    other_model: list[str] = field(default_factory=list)

    @property
    def ignored(self) -> int:
        return len(self.invalid_check_digit) + len(self.other_model)

    def summary(self) -> str:
        parts = [f"{len(self.keys)} chave(s) de NFC-e válidas"]
        if self.duplicates:
            parts.append(f"{self.duplicates} repetida(s) ignorada(s)")
        if self.invalid_check_digit:
            parts.append(f"{len(self.invalid_check_digit)} com dígito verificador inválido")
        if self.other_model:
            parts.append(f"{len(self.other_model)} de outro modelo (não é NFC-e 65)")
        return ", ".join(parts) + "."


def check_digit(first_43: str) -> int:
    total = 0
    weight = 2
    for digit in reversed(first_43):
        total += int(digit) * weight
        weight = 2 if weight == 9 else weight + 1
    remainder = total % 11
    return 0 if remainder < 2 else 11 - remainder


def has_valid_check_digit(key: str) -> bool:
    return len(key) == 44 and key.isdigit() and check_digit(key[:43]) == int(key[43])


def find_keys(value: object) -> list[str]:
    """Encontra chaves de 44 dígitos num texto ou célula.

    Aceita a chave com espaços, pontos ou traços entre os blocos, como
    aparece no DANFE NFC-e. Números de 44 dígitos gravados como inteiro
    também são aceitos; células com notação científica não têm a chave
    completa e são ignoradas.
    """
    if value is None or isinstance(value, bool):
        return []
    if isinstance(value, int):
        text = str(value)
    elif isinstance(value, float):
        return []
    else:
        text = str(value)
    direct = KEY_PATTERN.findall(text)
    if direct:
        return direct
    compact = SEPARATORS.sub("", text)
    return KEY_PATTERN.findall(compact)


def classify(candidates: Iterable[str]) -> KeyList:
    result = KeyList()
    seen: set[str] = set()
    for key in candidates:
        if key in seen:
            result.duplicates += 1
            continue
        seen.add(key)
        if not has_valid_check_digit(key):
            result.invalid_check_digit.append(key)
        elif key[20:22] != NFCE_MODEL:
            result.other_model.append(key)
        else:
            result.keys.append(key)
    return result


def parse_text(text: str) -> KeyList:
    candidates: list[str] = []
    for line in text.splitlines():
        candidates.extend(find_keys(line))
    return classify(candidates)


def _iter_workbook(path: Path) -> Iterable[object]:
    from openpyxl import load_workbook

    try:
        workbook = load_workbook(path, read_only=True, data_only=True)
    except Exception as exc:  # openpyxl lança vários tipos para arquivos inválidos
        raise KeyFileError(f"Não foi possível abrir a planilha: {exc}") from exc
    try:
        for sheet in workbook.worksheets:
            for row in sheet.iter_rows(values_only=True):
                yield from row
    finally:
        workbook.close()


def _iter_csv(path: Path) -> Iterable[object]:
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = raw.decode("latin-1")
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=";,\t|")
    except csv.Error:
        dialect = csv.excel
        dialect.delimiter = ";"
    for row in csv.reader(text.splitlines(), dialect):
        yield from row


def load_keys(path: Path) -> KeyList:
    path = Path(path)
    if not path.is_file():
        raise KeyFileError("Selecione uma planilha ou lista de chaves que exista.")
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        raise KeyFileError("Use uma planilha .xlsx, um arquivo .csv ou uma lista .txt.")
    if path.stat().st_size > MAX_INPUT_BYTES:
        raise KeyFileError("O arquivo passa de 50 MB. Divida a lista em partes menores.")

    if suffix in (".xlsx", ".xlsm"):
        cells = _iter_workbook(path)
    elif suffix == ".csv":
        cells = _iter_csv(path)
    else:
        try:
            return parse_text(path.read_text(encoding="utf-8-sig", errors="replace"))
        except OSError as exc:
            raise KeyFileError(f"Não foi possível ler o arquivo: {exc}") from exc

    candidates: list[str] = []
    for cell in cells:
        candidates.extend(find_keys(cell))
    result = classify(candidates)
    if not result.keys and not result.ignored:
        raise KeyFileError("Não encontrei nenhuma chave de acesso com 44 dígitos no arquivo.")
    return result
