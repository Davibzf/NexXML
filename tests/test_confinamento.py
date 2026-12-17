"""Confinamento dos caminhos do status e permissões dos arquivos do lote (N-01)."""

from __future__ import annotations

import json
import os
import stat

import pytest

from nexxml.portal import READY, target_path
from nexxml.report import build_rows, export_report
from nexxml.state import (
    DOWNLOADED,
    STATE_FILE,
    OutputError,
    StateStore,
    confined_file,
    validate_output_directory,
)

from helpers import FakePage, make_key, nfce_xml
from test_portal_state import run_batch

posix_only = pytest.mark.skipif(os.name == "nt", reason="permissões POSIX")


def _write_state(folder, key, file):
    payload = {"app": "NexXML", "version": 2, "items": {key: {"status": DOWNLOADED, "file": file}}}
    (folder / STATE_FILE).write_text(json.dumps(payload), encoding="utf-8")


def test_report_reads_valid_xml_inside_folder(tmp_path):
    key = make_key(1)
    path = target_path(tmp_path, key)
    path.parent.mkdir(parents=True)
    path.write_bytes(nfce_xml(key, "12.34"))
    _write_state(tmp_path, key, f"2026-08/{key}-nfce.xml")
    row = build_rows(StateStore(tmp_path), [key])[0]
    assert row.number == "1"
    assert str(row.total) == "12.34"


@pytest.mark.parametrize(
    "reference",
    [
        "../fora/{key}-nfce.xml",
        "2026-08/../../fora/{key}-nfce.xml",
        "/tmp/{key}-nfce.xml",
        "C:/Windows/{key}-nfce.xml",
        "outro-nome.xml",
        "2026-08/{other}-nfce.xml",
    ],
)
def test_report_refuses_reference_outside_expected_names(tmp_path, reference):
    key, other = make_key(1), make_key(2)
    outside = tmp_path.parent / f"{tmp_path.name}-fora"
    outside.mkdir()
    (outside / f"{key}-nfce.xml").write_bytes(nfce_xml(key))
    folder = tmp_path / "lote"
    folder.mkdir()
    _write_state(folder, key, reference.format(key=key, other=other))
    row = build_rows(StateStore(folder), [key])[0]
    assert row.number == "" and row.total is None
    assert "ignorado" in row.message


def test_report_refuses_symlink_leaving_folder(tmp_path):
    key = make_key(1)
    outside = tmp_path / "fora"
    outside.mkdir()
    (outside / f"{key}-nfce.xml").write_bytes(nfce_xml(key))
    folder = tmp_path / "lote"
    folder.mkdir()
    try:
        (folder / "2026-08").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("sistema sem permissão para criar link simbólico")
    _write_state(folder, key, f"2026-08/{key}-nfce.xml")
    row = build_rows(StateStore(folder), [key])[0]
    assert row.total is None
    assert "fora da pasta" in row.message
    with pytest.raises(OutputError):
        confined_file(folder, f"2026-08/{key}-nfce.xml", key)


def test_existing_file_through_symlink_is_not_reused(tmp_path):
    key = make_key(1)
    outside = tmp_path / "fora"
    outside.mkdir()
    (outside / f"{key}-nfce.xml").write_bytes(nfce_xml(key))
    folder = tmp_path / "lote"
    folder.mkdir()
    try:
        (folder / "2026-08").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("sistema sem permissão para criar link simbólico")
    page = FakePage([READY], {key: nfce_xml(key)})
    store, events, _clock = run_batch(folder, [key], page, query_retries=1)
    assert page.gotos == 1  # não aproveitou o arquivo de fora; tentou baixar
    assert any("fora da pasta" in event.message for event in events)
    assert store.get(key).status != DOWNLOADED


def test_resume_of_legitimate_batch_still_works(tmp_path):
    keys = [make_key(1), make_key(2)]
    page = FakePage([READY, READY], {key: nfce_xml(key) for key in keys})
    run_batch(tmp_path, keys, page)
    again = FakePage([])
    store, _events, _clock = run_batch(tmp_path, keys, again)
    assert again.gotos == 0
    assert all(store.get(key).status == DOWNLOADED for key in keys)
    assert all(row.total is not None for row in build_rows(store, keys))


def test_state_ignores_keys_that_are_not_44_digits(tmp_path):
    key = make_key(1)
    bad = "1" * 43 + "x"
    payload = {"items": {key: {"status": "PENDENTE"}, bad: {"status": "PENDENTE"}}}
    (tmp_path / STATE_FILE).write_text(json.dumps(payload), encoding="utf-8")
    assert list(StateStore(tmp_path).items) == [key]


@posix_only
def test_outputs_are_private(tmp_path):
    folder = validate_output_directory(tmp_path / "nova")
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    key = make_key(1)
    page = FakePage([READY], {key: nfce_xml(key)})
    store, _events, _clock = run_batch(folder, [key], page)
    xml = target_path(folder, key)
    assert stat.S_IMODE(xml.stat().st_mode) == 0o600
    assert stat.S_IMODE(xml.parent.stat().st_mode) == 0o700
    assert stat.S_IMODE((folder / STATE_FILE).stat().st_mode) == 0o600
    for path in export_report(store, [key]):
        assert stat.S_IMODE(path.stat().st_mode) == 0o600


@posix_only
def test_corrupted_state_backup_is_private(tmp_path):
    (tmp_path / STATE_FILE).write_text("{quebrado", encoding="utf-8")
    os.chmod(tmp_path / STATE_FILE, 0o644)
    store = StateStore(tmp_path)
    assert store.recovered_from is not None
    assert stat.S_IMODE(store.recovered_from.stat().st_mode) == 0o600


def test_existing_folder_permissions_are_not_changed(tmp_path):
    folder = tmp_path / "existente"
    folder.mkdir()
    before = folder.stat().st_mode
    validate_output_directory(folder)
    assert folder.stat().st_mode == before
