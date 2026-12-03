from __future__ import annotations

from googleapiclient.discovery import build

from src.ingestion.google_drive_client import authenticate_write
from src.review.ke24_review_google_sheets import (
    SHEET_TITLE,
    get_spreadsheet_id,
    verify_private_review_sheet,
)


def main():
    spreadsheet_id = get_spreadsheet_id()
    credentials = authenticate_write()
    sheets = build("sheets", "v4", credentials=credentials, cache_discovery=False)
    drive = build("drive", "v3", credentials=credentials, cache_discovery=False)
    sheet_id = verify_private_review_sheet(sheets, drive, spreadsheet_id)

    sheets.spreadsheets().batchUpdate(
        spreadsheetId=spreadsheet_id,
        body={"requests": [{"updateDimensionProperties": {
            "range": {
                "sheetId": sheet_id,
                "dimension": "COLUMNS",
                "startIndex": 3,
                "endIndex": 4,
            },
            "properties": {"hiddenByUser": True},
            "fields": "hiddenByUser",
        }}], "includeSpreadsheetInResponse": False},
    ).execute()

    result = sheets.spreadsheets().get(
        spreadsheetId=spreadsheet_id,
        ranges=[f"'{SHEET_TITLE}'!D:D"],
        includeGridData=True,
        fields="sheets(properties(sheetId,title),data(columnMetadata(hiddenByUser)))",
    ).execute()
    tabs = [
        tab for tab in result.get("sheets", [])
        if tab.get("properties", {}).get("sheetId") == sheet_id
    ]
    metadata = tabs[0].get("data", [{}])[0].get("columnMetadata", []) if tabs else []
    if not metadata or metadata[0].get("hiddenByUser") is not True:
        raise RuntimeError("A coluna foi ocultada, mas a verificacao nao confirmou a alteracao.")

    print("classification_status: coluna D ocultada na fila operacional.")
    print("A informacao continua disponivel ao pipeline para rastreabilidade.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
