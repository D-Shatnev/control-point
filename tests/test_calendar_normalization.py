"""Tests for CSV/XLSX/XLS calendar normalization before PPR generation."""
# ruff: noqa: E501

from __future__ import annotations

from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

import pytest

from control_point.application.calendar_normalization import CalendarNormalizationError, normalize_calendar


def _xlsx_bytes() -> bytes:
    """Build a compact valid XLSX fixture without a spreadsheet writer dependency."""
    files = {
        "[Content_Types].xml": """<?xml version='1.0' encoding='UTF-8'?>
            <Types xmlns='http://schemas.openxmlformats.org/package/2006/content-types'>
              <Default Extension='rels' ContentType='application/vnd.openxmlformats-package.relationships+xml'/>
              <Default Extension='xml' ContentType='application/xml'/>
              <Override PartName='/xl/workbook.xml' ContentType='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml'/>
              <Override PartName='/xl/worksheets/sheet1.xml' ContentType='application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml'/>
            </Types>""",
        "_rels/.rels": """<?xml version='1.0' encoding='UTF-8'?>
            <Relationships xmlns='http://schemas.openxmlformats.org/package/2006/relationships'>
              <Relationship Id='rId1' Type='http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument' Target='xl/workbook.xml'/>
            </Relationships>""",
        "xl/workbook.xml": """<?xml version='1.0' encoding='UTF-8'?>
            <workbook xmlns='http://schemas.openxmlformats.org/spreadsheetml/2006/main' xmlns:r='http://schemas.openxmlformats.org/officeDocument/2006/relationships'>
              <sheets><sheet name='Calendar' sheetId='1' r:id='rId1'/></sheets>
            </workbook>""",
        "xl/_rels/workbook.xml.rels": """<?xml version='1.0' encoding='UTF-8'?>
            <Relationships xmlns='http://schemas.openxmlformats.org/package/2006/relationships'>
              <Relationship Id='rId1' Type='http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet' Target='worksheets/sheet1.xml'/>
            </Relationships>""",
        "xl/worksheets/sheet1.xml": """<?xml version='1.0' encoding='UTF-8'?>
            <worksheet xmlns='http://schemas.openxmlformats.org/spreadsheetml/2006/main'>
              <sheetData>
                <row r='1'><c r='A1' t='inlineStr'><is><t>name</t></is></c><c r='B1' t='inlineStr'><is><t>start</t></is></c><c r='C1' t='inlineStr'><is><t>stop</t></is></c></row>
                <row r='2'><c r='A2' t='inlineStr'><is><t>Earthwork</t></is></c><c r='B2' t='inlineStr'><is><t>2026-01-01</t></is></c><c r='C2' t='inlineStr'><is><t>2026-01-02</t></is></c></row>
              </sheetData>
            </worksheet>""",
    }
    stream = BytesIO()
    with ZipFile(stream, "w", ZIP_DEFLATED) as archive:
        for filename, content in files.items():
            archive.writestr(filename, content)
    return stream.getvalue()


def test_normalize_calendar_keeps_csv_and_converts_xlsx() -> None:
    """The generator receives the same UTF-8 CSV contract for both UI formats."""
    csv_content = b"name,start,stop\nEarthwork,2026-01-01,2026-01-02\n"

    assert normalize_calendar("calendar.csv", csv_content) == csv_content
    assert normalize_calendar("calendar.xlsx", _xlsx_bytes()).decode("utf-8").splitlines() == csv_content.decode(
        "utf-8"
    ).splitlines()


@pytest.mark.parametrize("filename", ["calendar.xls", "calendar.xlsx", "calendar.txt"])
def test_normalize_calendar_rejects_invalid_spreadsheet_content(filename: str) -> None:
    """Unreadable binary spreadsheets and unsupported extensions fail clearly."""
    with pytest.raises(CalendarNormalizationError):
        normalize_calendar(filename, b"not a spreadsheet")
