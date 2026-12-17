"""Relatório literal e distinção entre XML conferido e XML autorizado (N-02)."""

from __future__ import annotations

import csv
import json
from decimal import Decimal

import pytest
from openpyxl import load_workbook

from nexxml.portal import READY, target_path
from nexxml.report import build_rows, export_report
from nexxml.state import DOWNLOADED, FAILED, STATE_FILE, StateStore
from nexxml.xmlcheck import XmlCheckError, parse_xml

from helpers import FakePage, make_key, nfce_xml
from test_portal_state import run_batch

FORMULAS = ['=1+1', '+SOMA(A1)', '-2+3', '@HIPERLINK("x")', '\t=1', '\r=1', ' =1+1']


def _store_with_xml(folder, key, payload):
    path = target_path(folder, key)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    store = StateStore(folder)
    store.set(key, DOWNLOADED, "ok", f"2026-08/{key}-nfce.xml")
    return store


def test_authorized_output_is_representative():
    key = make_key(7)
    summary = parse_xml(nfce_xml(key), key)
    assert summary.authorized
    assert summary.authorization_problem == ""
    assert summary.protocol_key == key


def test_protocol_missing_is_structurally_valid_but_not_authorized():
    key = make_key(1)
    payload = nfce_xml(key)
    start = payload.index(b"<protNFe")
    end = payload.index(b"</protNFe>") + len(b"</protNFe>")
    summary = parse_xml(payload[:start] + payload[end:], key)
    assert not summary.authorized
    assert "não traz protocolo" in summary.authorization_problem


def test_protocol_without_key_or_with_other_status_is_not_authorized():
    key = make_key(1)
    no_key = nfce_xml(key).replace(f"<chNFe>{key}</chNFe>".encode(), b"")
    assert "chave" in parse_xml(no_key, key).authorization_problem
    denied = parse_xml(nfce_xml(key, status="302"), key)
    assert not denied.authorized
    assert "cStat 302" in denied.authorization_problem
    assert parse_xml(nfce_xml(key, status="150"), key).authorized


def test_divergent_protocol_key_is_rejected_even_if_second():
    key, other = make_key(1), make_key(2)
    extra = f'<protNFe versao="4.00"><infProt><chNFe>{other}</chNFe><cStat>100</cStat></infProt></protNFe>'
    payload = nfce_xml(key).replace(b"</nfeProc>", extra.encode() + b"</nfeProc>")
    with pytest.raises(XmlCheckError, match="outra chave"):
        parse_xml(payload, key)


def test_fields_out_of_layout_are_dropped():
    key = make_key(1)
    payload = (
        nfce_xml(key, total="NaN")
        .replace(b"<nNF>1</nNF>", b"<nNF>=1+1</nNF>")
        .replace(b"<serie>1</serie>", b"<serie>001</serie>")
        .replace(f"<CNPJ>{key[6:20]}</CNPJ>".encode(), b"<CNPJ>@cmd</CNPJ>")
    )
    summary = parse_xml(payload, key)
    assert summary.number == "" and summary.series == "" and summary.issuer_cnpj == ""
    assert summary.total is None
    assert parse_xml(nfce_xml(key, total="-5.00"), key).total is None
    assert parse_xml(nfce_xml(key, total="0.00"), key).total == Decimal("0.00")


def test_invalid_date_is_flagged_not_copied(tmp_path):
    key = make_key(1)
    payload = nfce_xml(key).replace(b"2026-08-14T10:22:31-03:00", b"=HIPERLINK(\"x\")")
    row = build_rows(_store_with_xml(tmp_path, key, payload), [key])[0]
    assert row.issued_at == "Data inválida"
    assert "Data de emissão" in row.message


def test_report_flags_xml_without_authorization(tmp_path):
    key = make_key(1)
    store = _store_with_xml(tmp_path, key, nfce_xml(key, status="110"))
    row = build_rows(store, [key])[0]
    assert row.status == DOWNLOADED
    assert "não indica uso autorizado" in row.message


def test_batch_message_distinguishes_authorized(tmp_path):
    good, bad = make_key(1), make_key(2)
    page = FakePage([READY, READY], {good: nfce_xml(good), bad: nfce_xml(bad, status="302")})
    store, events, _clock = run_batch(tmp_path, [good, bad], page)
    assert store.get(good).status == store.get(bad).status == DOWNLOADED
    assert "Protocolo de autorização presente" in store.get(good).message
    assert "cStat 302" in store.get(bad).message
    assert any("cStat 302" in event.message for event in events if event.key == bad)


@pytest.mark.parametrize("text", FORMULAS)
def test_every_external_text_is_literal(tmp_path, text):
    key = make_key(1)
    payload = {"items": {key: {"status": FAILED, "message": text, "file": text}}}
    (tmp_path / STATE_FILE).write_text(json.dumps(payload), encoding="utf-8")
    store = StateStore(tmp_path)
    xlsx, csv_path = export_report(store, [key])

    with open(csv_path, encoding="utf-8-sig", newline="") as handle:
        row = list(csv.reader(handle, delimiter=";"))[1]
    assert row[0] == key
    assert row[7] == "'" + text and row[8] == "'" + text

    sheet = load_workbook(xlsx).active
    for cell in sheet[2]:
        assert cell.data_type != "f"
    assert sheet["I2"].value.startswith("'")  # o XML da planilha troca \r por \n na leitura
    assert sheet["I2"].value[1:].replace("\n", "\r") == text.replace("\n", "\r")


def test_leading_zeros_and_text_types_preserved(tmp_path):
    key = make_key(1, cnpj="01222333000108")
    store = _store_with_xml(tmp_path, key, nfce_xml(key).replace(b"<serie>1</serie>", b"<serie>0</serie>"))
    xlsx, csv_path = export_report(store, [key])
    sheet = load_workbook(xlsx).active
    assert sheet["A2"].value == key and sheet["A2"].data_type == "s"
    assert sheet["G2"].value == "01222333000108" and sheet["G2"].number_format == "@"
    assert sheet["D2"].value == 0
    assert "01222333000108" in csv_path.read_text(encoding="utf-8-sig")
