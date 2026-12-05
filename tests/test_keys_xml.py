from __future__ import annotations

from decimal import Decimal

import pytest
from openpyxl import Workbook

from nexxml.keys import AccessKey, KeyFileError, find_keys, has_valid_check_digit, load_keys, parse_text
from nexxml.xmlcheck import XmlCheckError, parse_xml

from helpers import make_key, nfce_xml


def test_check_digit_known_examples():
    key = make_key(42)
    assert has_valid_check_digit(key)
    wrong = key[:43] + str((int(key[43]) + 1) % 10)
    assert not has_valid_check_digit(wrong)


def test_access_key_fields():
    key = AccessKey(make_key(1234, period="2608", uf="23"))
    assert key.uf == "23"
    assert key.period == "2026-08"
    assert key.cnpj == "11222333000181"
    assert key.model == "65"
    assert key.number == 1234


def test_find_keys_accepts_grouped_key_and_integer_cells():
    key = make_key(7)
    grouped = " ".join(key[i : i + 4] for i in range(0, 44, 4))
    assert find_keys(grouped) == [key]
    assert find_keys(int(key)) == [key]
    assert find_keys(float(1e43)) == []
    assert find_keys(None) == []


def test_parse_text_classifies_duplicates_invalid_and_other_model():
    good = make_key(1)
    other_model = make_key(2, model="55")
    bad_dv = make_key(3)[:43] + str((int(make_key(3)[43]) + 1) % 10)
    result = parse_text("\n".join([good, good, other_model, bad_dv]))
    assert result.keys == [good]
    assert result.duplicates == 1
    assert result.other_model == [other_model]
    assert result.invalid_check_digit == [bad_dv]
    assert "1 chave(s) de NFC-e válidas" in result.summary()


def test_load_keys_from_xlsx_csv_and_txt(tmp_path):
    keys = [make_key(n) for n in range(1, 4)]
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["Chave de acesso", "Valor"])
    for key in keys:
        sheet.append([key, 10.5])
    workbook.save(tmp_path / "lista.xlsx")
    assert load_keys(tmp_path / "lista.xlsx").keys == keys

    (tmp_path / "lista.csv").write_text("chave;valor\n" + "\n".join(f"{k};1,00" for k in keys), encoding="cp1252")
    assert load_keys(tmp_path / "lista.csv").keys == keys

    (tmp_path / "lista.txt").write_text("\n".join(keys), encoding="utf-8")
    assert load_keys(tmp_path / "lista.txt").keys == keys


def test_load_keys_errors(tmp_path):
    with pytest.raises(KeyFileError):
        load_keys(tmp_path / "nao-existe.xlsx")
    (tmp_path / "vazia.csv").write_text("nada aqui", encoding="utf-8")
    with pytest.raises(KeyFileError, match="Não encontrei"):
        load_keys(tmp_path / "vazia.csv")
    (tmp_path / "doc.pdf").write_bytes(b"%PDF")
    with pytest.raises(KeyFileError, match="Use uma planilha"):
        load_keys(tmp_path / "doc.pdf")


def test_parse_xml_reads_summary():
    key = make_key(99)
    summary = parse_xml(nfce_xml(key, total="89.90"), key)
    assert summary.number == "99"
    assert summary.total == Decimal("89.90")
    assert summary.issuer_cnpj == key[6:20]
    assert summary.authorized
    assert summary.protocol == "123456789012345"


def test_parse_xml_rejects_wrong_key_empty_and_invalid():
    key = make_key(1)
    with pytest.raises(XmlCheckError, match="não corresponde"):
        parse_xml(nfce_xml(make_key(2)), key)
    with pytest.raises(XmlCheckError, match="vazio"):
        parse_xml(b"<a/>", key)
    with pytest.raises(XmlCheckError, match="não é XML"):
        parse_xml(b"<html><body>Erro no portal</body>", key)


def test_parse_xml_blocks_entity_expansion():
    key = make_key(1)
    bomb = (
        b'<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;&lol;">]>'
        b"<nfeProc>&lol2;</nfeProc>"
    )
    with pytest.raises(XmlCheckError):
        parse_xml(bomb, key)


def test_parse_xml_rejects_protocol_of_other_key():
    key = make_key(1)
    payload = nfce_xml(key).replace(f"<chNFe>{key}</chNFe>".encode(), f"<chNFe>{make_key(5)}</chNFe>".encode())
    with pytest.raises(XmlCheckError, match="protocolo"):
        parse_xml(payload, key)
