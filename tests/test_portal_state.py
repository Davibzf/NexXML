from __future__ import annotations

import json

import pytest
from openpyxl import load_workbook

from nexxml.portal import (
    CERTIFICATE_MISMATCH,
    CONSULT_SELECTOR,
    IP_BLOCKED,
    OUTCOME_SCRIPT,
    READY,
    JobOptions,
    PortalDownloader,
    classify_portal_text,
    target_path,
)
from nexxml.report import build_rows, export_report
from nexxml.settings import Settings
from nexxml.state import (
    DOWNLOADED,
    FAILED,
    LEGACY_STATE_FILE,
    PENDING,
    REJECTED,
    STATE_FILE,
    OutputError,
    RunLock,
    StateStore,
    validate_output_directory,
)

from helpers import FakeClock, FakePage, fake_factory, make_key, nfce_xml


def run_batch(tmp_path, keys, page, **options):
    clock = FakeClock()
    events = []
    store = StateStore(tmp_path)
    job = JobOptions(tmp_path, normal_wait_seconds=options.pop("normal", 5), ip_wait_seconds=options.pop("ip", 10), **options)
    downloader = PortalDownloader(keys, job, store, events.append, fake_factory(page), sleep=clock.sleep, clock=clock)
    downloader.run()
    return store, events, clock


def test_outcome_script_and_text_classification():
    assert "#btnExportar" in OUTCOME_SCRIPT
    assert classify_portal_text("IP não autorizado") == IP_BLOCKED
    assert classify_portal_text("O CNPJ base do Certificado Digital não confere") == CERTIFICATE_MISMATCH
    assert classify_portal_text("Consulta realizada") is None


def test_successful_batch_saves_by_period_and_waits_between_queries(tmp_path):
    keys = [make_key(1), make_key(2)]
    page = FakePage([READY, READY], {key: nfce_xml(key) for key in keys})
    store, events, clock = run_batch(tmp_path, keys, page)

    for key in keys:
        assert target_path(tmp_path, key).exists()
        assert store.get(key).status == DOWNLOADED
        assert store.get(key).file == f"2026-08/{key}-nfce.xml"
    assert page.clicks.count(CONSULT_SELECTOR) == 2
    assert clock.slept >= 5
    assert events[-1].kind == "finished"
    saved = json.loads((tmp_path / STATE_FILE).read_text(encoding="utf-8"))
    assert saved["app"] == "NexXML"
    assert "certificado" not in json.dumps(saved).lower()


def test_certificate_mismatch_is_rejected_and_skipped_next_time(tmp_path):
    key = make_key(1)
    store, _events, _clock = run_batch(tmp_path, [key], FakePage([CERTIFICATE_MISMATCH]))
    assert store.get(key).status == REJECTED

    page = FakePage([READY], {key: nfce_xml(key)})
    store, events, _clock = run_batch(tmp_path, [key], page)
    assert page.gotos == 0
    assert any(event.status == REJECTED for event in events)


def test_ip_block_retries_with_backoff_then_downloads(tmp_path):
    key = make_key(1)
    page = FakePage([IP_BLOCKED, READY], {key: nfce_xml(key)})
    store, _events, clock = run_batch(tmp_path, [key], page, ip=10)
    assert store.get(key).status == DOWNLOADED
    assert clock.slept >= 10


def test_ip_block_on_last_attempt_stops_batch_and_keeps_pending(tmp_path):
    keys = [make_key(1), make_key(2)]
    page = FakePage([IP_BLOCKED, IP_BLOCKED], {})
    store, events, clock = run_batch(tmp_path, keys, page, ip=10, query_retries=2)
    assert store.get(keys[0]).status == PENDING
    assert store.get(keys[1]).status == PENDING
    assert page.gotos == 2
    assert events[-1].kind == "finished"
    assert "continua" in events[-1].message


def test_wrong_xml_from_portal_fails_after_retries(tmp_path):
    key = make_key(1)
    page = FakePage([READY, READY], {key: nfce_xml(make_key(9))})
    store, _events, _clock = run_batch(tmp_path, [key], page, query_retries=2)
    assert store.get(key).status == FAILED
    assert "não corresponde" in store.get(key).message
    assert not target_path(tmp_path, key).exists()
    assert not list(tmp_path.rglob("*.part"))


def test_field_mismatch_never_clicks_consult(tmp_path):
    key = make_key(1)
    page = FakePage([READY], {key: nfce_xml(key)}, mangle_field=True)
    store, _events, _clock = run_batch(tmp_path, [key], page, query_retries=1)
    assert store.get(key).status == FAILED
    assert CONSULT_SELECTOR not in page.clicks


def test_timeout_without_portal_answer_marks_failure(tmp_path):
    key = make_key(1)
    store, _events, clock = run_batch(tmp_path, [key], FakePage([None]), query_retries=1)
    assert store.get(key).status == FAILED
    assert "120 segundos" in store.get(key).message
    assert clock.slept >= 120


def test_existing_files_are_reused_including_legacy_name(tmp_path):
    first, second = make_key(1), make_key(2)
    path = target_path(tmp_path, first)
    path.parent.mkdir(parents=True)
    path.write_bytes(nfce_xml(first))
    (tmp_path / f"xmlDfe-{second}.xml").write_bytes(nfce_xml(second))
    page = FakePage([])
    store, _events, _clock = run_batch(tmp_path, [first, second], page)
    assert page.gotos == 0
    assert store.get(first).status == DOWNLOADED
    assert store.get(second).file == f"xmlDfe-{second}.xml"


def test_stop_ends_batch_without_failing_items(tmp_path):
    keys = [make_key(1), make_key(2)]
    page = FakePage([READY, READY], {key: nfce_xml(key) for key in keys})
    clock = FakeClock()
    events = []
    store = StateStore(tmp_path)
    downloader = PortalDownloader(keys, JobOptions(tmp_path, 30, 10), store, events.append, fake_factory(page), sleep=clock.sleep, clock=clock)

    def emit(event):
        events.append(event)
        if event.kind == "item":
            downloader.stop()

    downloader.emit = emit
    downloader.run()
    assert store.get(keys[0]).status == DOWNLOADED
    assert store.get(keys[1]).status == PENDING
    assert events[-1].kind == "finished"


def test_options_validation(tmp_path):
    with pytest.raises(ValueError):
        JobOptions(tmp_path, normal_wait_seconds=-1).validated()
    with pytest.raises(ValueError):
        JobOptions(tmp_path, ip_wait_seconds=0).validated()
    with pytest.raises(ValueError):
        JobOptions(tmp_path, browser="firefox").validated()


def test_state_recovers_from_corruption_and_reads_legacy(tmp_path):
    (tmp_path / STATE_FILE).write_text("{quebrado", encoding="utf-8")
    store = StateStore(tmp_path)
    assert store.items == {}
    assert store.recovered_from and store.recovered_from.exists()

    other = tmp_path / "antigo"
    other.mkdir()
    key = make_key(1)
    (other / LEGACY_STATE_FILE).write_text(json.dumps({"items": {key: {"status": "BAIXADO"}, "curta": {}}}), encoding="utf-8")
    legacy = StateStore(other)
    assert list(legacy.items) == [key]
    assert legacy.get(key).status == DOWNLOADED


def test_run_lock_blocks_second_batch(tmp_path):
    with RunLock(tmp_path):
        with pytest.raises(OutputError):
            with RunLock(tmp_path):
                pass
    with RunLock(tmp_path):
        pass


def test_validate_output_directory(tmp_path):
    with pytest.raises(OutputError):
        validate_output_directory("")
    file_path = tmp_path / "arquivo.txt"
    file_path.write_text("x")
    with pytest.raises(OutputError, match="é um arquivo"):
        validate_output_directory(file_path)
    created = validate_output_directory(tmp_path / "nova" / "pasta")
    assert created.is_dir()


def test_report_exports_xlsx_and_csv_with_totals(tmp_path):
    keys = [make_key(1), make_key(2), make_key(3)]
    page = FakePage([READY, CERTIFICATE_MISMATCH, READY], {keys[0]: nfce_xml(keys[0], "10.50"), keys[2]: nfce_xml(keys[2], "4.50")})
    store, _events, _clock = run_batch(tmp_path, keys, page)
    rows = build_rows(store, keys)
    assert [row.status for row in rows] == [DOWNLOADED, REJECTED, DOWNLOADED]

    xlsx, csv_path = export_report(store, keys)
    sheet = load_workbook(xlsx).active
    assert sheet["A2"].value == keys[0]
    assert sheet["F2"].value == 10.5
    total_row = [row for row in sheet.iter_rows(values_only=True) if row and row[0] == "Total baixado"][0]
    assert total_row[5] == 15.0
    text = csv_path.read_text(encoding="utf-8-sig")
    assert "10,50" in text and "REJEITADO" in text


def test_report_neutralizes_formulas(tmp_path):
    key = make_key(1)
    store = StateStore(tmp_path)
    store.set(key, FAILED, "=HYPERLINK(\"http://x\")")
    _xlsx, csv_path = export_report(store, [key])
    assert "'=HYPERLINK" in csv_path.read_text(encoding="utf-8-sig")


def test_settings_roundtrip_ignores_bad_types(tmp_path):
    path = tmp_path / "config.json"
    Settings(output_dir="C:/XML", normal_wait_seconds=50).save(path)
    assert Settings.load(path).normal_wait_seconds == 50
    path.write_text(json.dumps({"normal_wait_seconds": "muito", "browser": 3}), encoding="utf-8")
    loaded = Settings.load(path)
    assert loaded.normal_wait_seconds == 40 and loaded.browser == "auto"
