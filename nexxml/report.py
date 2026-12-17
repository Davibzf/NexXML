"""Relatório do lote em Excel e CSV, lido a partir do estado e dos XMLs."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from .state import DOWNLOADED, OutputError, StateStore, confined_file, restrict_permissions
from .xmlcheck import XmlCheckError, check_file

HEADERS = ("Chave", "Situação", "Número", "Série", "Emissão", "Valor (R$)", "CNPJ do emitente", "Arquivo", "Mensagem")
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


@dataclass
class ReportRow:
    key: str
    status: str
    number: str = ""
    series: str = ""
    issued_at: str = ""
    total: Decimal | None = None
    issuer_cnpj: str = ""
    file: str = ""
    message: str = ""


def _issued_date(value: str) -> str:
    if not value:
        return ""
    try:
        return datetime.fromisoformat(value).strftime("%d/%m/%Y %H:%M")
    except ValueError:
        return value[:19]


def build_rows(store: StateStore, keys: list[str]) -> list[ReportRow]:
    rows: list[ReportRow] = []
    for key in keys:
        item = store.get(key)
        row = ReportRow(key=key, status=item.status, file=item.file, message=item.message)
        if item.status == DOWNLOADED and item.file:
            try:
                path = confined_file(store.output_dir, item.file, key)
            except OutputError as exc:
                row.message = str(exc)
                rows.append(row)
                continue
            try:
                summary = check_file(path, key)
                row.number = summary.number
                row.series = summary.series
                row.issued_at = _issued_date(summary.issued_at)
                row.total = summary.total
                row.issuer_cnpj = summary.issuer_cnpj
            except XmlCheckError as exc:
                row.message = f"XML não confere mais: {exc}"
        rows.append(row)
    return rows


def _safe(value: str) -> str:
    return "'" + value if value.startswith(FORMULA_PREFIXES) else value


def write_csv(rows: list[ReportRow], path: Path) -> Path:
    with open(path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle, delimiter=";")
        writer.writerow(HEADERS)
        for row in rows:
            total = f"{row.total:.2f}".replace(".", ",") if row.total is not None else ""
            writer.writerow(
                [
                    row.key,
                    row.status,
                    row.number,
                    row.series,
                    row.issued_at,
                    total,
                    row.issuer_cnpj,
                    _safe(row.file),
                    _safe(row.message),
                ]
            )
    return path


def write_xlsx(rows: list[ReportRow], path: Path) -> Path:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Lote NFC-e"
    sheet.append(list(HEADERS))
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FAF9F5")
        cell.fill = PatternFill("solid", fgColor="181715")
        cell.alignment = Alignment(vertical="center")

    for row in rows:
        sheet.append(
            [
                row.key,
                row.status,
                int(row.number) if row.number.isdigit() else row.number,
                int(row.series) if row.series.isdigit() else row.series,
                row.issued_at,
                float(row.total) if row.total is not None else None,
                row.issuer_cnpj,
                _safe(row.file),
                _safe(row.message),
            ]
        )
    for cell in sheet["A"][1:]:
        cell.number_format = "@"
    for cell in sheet["F"][1:]:
        cell.number_format = '"R$" #,##0.00'

    downloaded = [row.total for row in rows if row.total is not None]
    sheet.append([])
    sheet.append(["Total baixado", f"{len(downloaded)} nota(s)", None, None, None, float(sum(downloaded, Decimal(0)))])
    total_row = sheet.max_row
    sheet.cell(total_row, 1).font = Font(bold=True)
    sheet.cell(total_row, 6).font = Font(bold=True)
    sheet.cell(total_row, 6).number_format = '"R$" #,##0.00'

    widths = (48, 12, 10, 7, 18, 14, 18, 46, 60)
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = f"A1:I{len(rows) + 1}"
    workbook.save(path)
    return path


def export_report(store: StateStore, keys: list[str]) -> tuple[Path, Path]:
    rows = build_rows(store, keys)
    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    xlsx = write_xlsx(rows, store.output_dir / f"relatorio_nexxml_{stamp}.xlsx")
    csv_path = write_csv(rows, store.output_dir / f"relatorio_nexxml_{stamp}.csv")
    for path in (xlsx, csv_path):
        restrict_permissions(path)
    return xlsx, csv_path
