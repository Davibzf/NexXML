"""Validação do XML baixado e leitura do resumo da NFC-e.

A conferência é estrutural: XML bem formado, sem DTD, com o ``infNFe`` da
chave pedida e, se houver protocolo, com a mesma chave nele. "Autorizado"
quer dizer só que o protocolo dentro do arquivo está presente, é da mesma
chave e traz ``cStat`` de uso autorizado. O NexXML não confere a assinatura
digital do XML nem consulta a situação atual da nota na SEFAZ (uma nota
autorizada pode ter sido cancelada depois por evento).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

from defusedxml import ElementTree as SafeET
from defusedxml.common import DefusedXmlException
from xml.etree.ElementTree import Element, ParseError

MAX_XML_BYTES = 5 * 1024 * 1024
MIN_XML_BYTES = 20
AUTHORIZED_CODES = ("100", "150")  # autorizado o uso; autorizado fora de prazo

# Formatos do leiaute da NF-e/NFC-e. Valor fora do formato não vai para o relatório.
NUMBER_PATTERN = re.compile(r"[1-9][0-9]{0,8}")
SERIES_PATTERN = re.compile(r"0|[1-9][0-9]{0,2}")
CNPJ_PATTERN = re.compile(r"[0-9]{14}")
CSTAT_PATTERN = re.compile(r"[0-9]{3}")
PROTOCOL_PATTERN = re.compile(r"[0-9]{15}")


class XmlCheckError(ValueError):
    """O arquivo não é o XML esperado. A mensagem pode ser exibida ao usuário."""


@dataclass(frozen=True)
class NfceSummary:
    key: str
    number: str = ""
    series: str = ""
    issued_at: str = ""
    issuer_cnpj: str = ""
    issuer_name: str = ""
    buyer_document: str = ""
    total: Decimal | None = None
    status_code: str = ""
    status_text: str = ""
    protocol: str = ""
    protocol_key: str = ""

    @property
    def authorization_problem(self) -> str:
        """Motivo para não tratar o XML como autorizado, ou vazio se o protocolo confere."""
        if not self.protocol_key and not self.status_code:
            return "o XML não traz protocolo de autorização"
        if self.protocol_key != self.key:
            return "o protocolo do XML não traz a chave da nota"
        if self.status_code not in AUTHORIZED_CODES:
            return f"o protocolo do XML não indica uso autorizado (cStat {self.status_code or 'ausente'})"
        return ""

    @property
    def authorized(self) -> bool:
        """Protocolo presente, da mesma chave e com cStat 100 ou 150. Não verifica assinatura."""
        return not self.authorization_problem


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child(parent: Element | None, *path: str) -> Element | None:
    node = parent
    for name in path:
        if node is None:
            return None
        node = next((item for item in node if _local(item.tag) == name), None)
    return node


def _text(parent: Element | None, *path: str) -> str:
    node = _child(parent, *path)
    return (node.text or "").strip() if node is not None else ""


def _matching(value: str, pattern: re.Pattern[str]) -> str:
    return value if pattern.fullmatch(value) else ""


def parse_xml(payload: bytes, key: str) -> NfceSummary:
    if len(payload) < MIN_XML_BYTES:
        raise XmlCheckError("O arquivo baixado está vazio ou incompleto.")
    if len(payload) > MAX_XML_BYTES:
        raise XmlCheckError("O arquivo baixado é grande demais para um XML de NFC-e.")
    try:
        root = SafeET.fromstring(payload, forbid_dtd=True)
    except (ParseError, DefusedXmlException) as exc:
        raise XmlCheckError("O portal retornou um arquivo que não é XML válido.") from exc

    expected_id = f"NFe{key}"
    inf_nfe = next(
        (node for node in root.iter() if _local(node.tag) == "infNFe" and node.attrib.get("Id") == expected_id),
        None,
    )
    if inf_nfe is None:
        raise XmlCheckError("O XML baixado não corresponde à chave consultada.")

    ide = _child(inf_nfe, "ide")
    emit = _child(inf_nfe, "emit")
    dest = _child(inf_nfe, "dest")
    total_text = _text(inf_nfe, "total", "ICMSTot", "vNF")
    try:
        total = Decimal(total_text) if total_text else None
    except InvalidOperation:
        total = None
    if total is not None and (not total.is_finite() or total < 0):
        total = None

    protocols = [node for node in root.iter() if _local(node.tag) == "infProt"]
    if any(_text(node, "chNFe") and _text(node, "chNFe") != key for node in protocols):
        raise XmlCheckError("O protocolo do XML pertence a outra chave.")
    inf_prot = next((node for node in protocols if _text(node, "chNFe") == key), protocols[0] if protocols else None)

    return NfceSummary(
        key=key,
        number=_matching(_text(ide, "nNF"), NUMBER_PATTERN),
        series=_matching(_text(ide, "serie"), SERIES_PATTERN),
        issued_at=_text(ide, "dhEmi")[:40],
        issuer_cnpj=_matching(_text(emit, "CNPJ"), CNPJ_PATTERN),
        issuer_name=_text(emit, "xNome")[:200],
        buyer_document=(_text(dest, "CPF") or _text(dest, "CNPJ") or _text(dest, "idEstrangeiro"))[:20],
        total=total,
        status_code=_matching(_text(inf_prot, "cStat"), CSTAT_PATTERN),
        status_text=_text(inf_prot, "xMotivo")[:255],
        protocol=_matching(_text(inf_prot, "nProt"), PROTOCOL_PATTERN),
        protocol_key=_text(inf_prot, "chNFe"),
    )


def check_file(path: Path, key: str) -> NfceSummary:
    try:
        size = path.stat().st_size
        if size > MAX_XML_BYTES:
            raise XmlCheckError("O arquivo baixado é grande demais para um XML de NFC-e.")
        payload = path.read_bytes()
    except OSError as exc:
        raise XmlCheckError("O arquivo do XML não pôde ser lido.") from exc
    return parse_xml(payload, key)
