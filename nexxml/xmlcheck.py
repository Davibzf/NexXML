"""Validação do XML baixado e leitura do resumo da NFC-e."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

from defusedxml import ElementTree as SafeET
from defusedxml.common import DefusedXmlException
from xml.etree.ElementTree import Element, ParseError

MAX_XML_BYTES = 5 * 1024 * 1024
MIN_XML_BYTES = 20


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

    @property
    def authorized(self) -> bool:
        return self.status_code in ("100", "150")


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

    inf_prot = next((node for node in root.iter() if _local(node.tag) == "infProt"), None)
    prot_key = _text(inf_prot, "chNFe")
    if inf_prot is not None and prot_key and prot_key != key:
        raise XmlCheckError("O protocolo do XML pertence a outra chave.")

    return NfceSummary(
        key=key,
        number=_text(ide, "nNF"),
        series=_text(ide, "serie"),
        issued_at=_text(ide, "dhEmi"),
        issuer_cnpj=_text(emit, "CNPJ"),
        issuer_name=_text(emit, "xNome"),
        buyer_document=_text(dest, "CPF") or _text(dest, "CNPJ") or _text(dest, "idEstrangeiro"),
        total=total,
        status_code=_text(inf_prot, "cStat"),
        status_text=_text(inf_prot, "xMotivo"),
        protocol=_text(inf_prot, "nProt"),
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
