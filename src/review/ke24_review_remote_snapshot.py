"""Optional private Drive baseline. Never fall back to local on remote failure."""
import json
import os
import re
import time
from contextlib import contextmanager
from io import BytesIO
from uuid import uuid4

from src.review.ke24_review_trusted_snapshot import (
    load_snapshot, signed_document, verify_document, exclusive_review_writer,
)

ENV = 'KE24_REVIEW_SNAPSHOT_FILE_ID'
NAME = 'ke24_review_signed_snapshot.json'
FIELDS = 'id,name,mimeType,shared,trashed,version,capabilities(canEdit),owners(emailAddress)'
LOCK_ID = 19240801
LOCK_KEY = 'KE24_REVIEW_WRITER_V1'


def configured_id():
    # Explicit environment wins; the tracked non-secret configuration is shared
    # by every clone. No automatic fallback when a configured remote fails.
    from pathlib import Path
    from dotenv import dotenv_values
    config = Path(__file__).resolve().parents[2] / 'config' / '.env'
    value = (os.environ.get(ENV) if ENV in os.environ else dotenv_values(config).get(ENV)) or ''
    value = value.strip()
    if value and not re.fullmatch(r'[A-Za-z0-9_-]{10,}', value):
        raise ValueError('ID do snapshot remoto invalido.')
    return value or None


def _meta(drive, file_id):
    result = drive.files().get(fileId=file_id, fields=FIELDS).execute()
    if (result.get('id') != file_id or result.get('name') != NAME
            or result.get('mimeType') != 'application/json'
            or result.get('shared') is not False or result.get('trashed') is not False
            or result.get('capabilities', {}).get('canEdit') is not True
            or not result.get('version')):
        raise RuntimeError('Snapshot remoto nao privado, invalido ou sem acesso; bloqueado.')
    return result


def read_remote(drive, file_id, key, spreadsheet_id, sheet_id):
    # Drive version includes metadata-only changes. Accept only a stable read.
    for attempt in range(4):
        before = _meta(drive, file_id)
        raw = drive.files().get_media(fileId=file_id).execute()
        rows = verify_document(key, json.loads(raw.decode('utf-8')), spreadsheet_id, sheet_id)
        if _meta(drive, file_id)['version'] == before['version']:
            return rows, before['version']
        if attempt < 3:
            time.sleep(0.5 * (attempt + 1))
    raise RuntimeError('Snapshot remoto mudou durante leitura; execute nova previa.')


def discover_remote(drive, spreadsheet_id):
    if not re.fullmatch(r'[A-Za-z0-9_-]+', spreadsheet_id):
        raise ValueError('ID da planilha invalido.')
    result = drive.files().list(q=f"name = '{NAME}' and trashed = false and appProperties has {{ key='ke24_review_sheet' and value='{spreadsheet_id}' }}",
                                fields='nextPageToken,incompleteSearch,files(id)', pageSize=100).execute()
    files = result.get('files', [])
    if result.get('nextPageToken') or result.get('incompleteSearch') or len(files) > 1:
        raise RuntimeError('Pesquisa do snapshot ambigua ou incompleta; bloqueado.')
    if not files:
        raise RuntimeError('Snapshot remoto ausente; migre uma vez com o administrador.')
    file_id = files[0]['id']
    _meta(drive, file_id)
    return file_id


def recovery_lock(sheets, spreadsheet_id):
    item = sheets.spreadsheets().developerMetadata().get(spreadsheetId=spreadsheet_id, metadataId=LOCK_ID).execute()
    if (item.get('metadataId') != LOCK_ID or item.get('metadataKey') != LOCK_KEY
            or not re.fullmatch(r'[a-f0-9]{32}', item.get('metadataValue', ''))
            or item.get('location', {}).get('spreadsheet') is not True):
        raise RuntimeError('Lock nao reconhecido; nao remover.')
    return item['metadataValue']


def release_recovered_lock(sheets, spreadsheet_id, owner):
    if recovery_lock(sheets, spreadsheet_id) != owner:
        raise RuntimeError('Lock mudou; nao remover.')
    _release(sheets.spreadsheets(), spreadsheet_id, owner)


def read_baseline(drive, key, spreadsheet_id, sheet_id, *, path=None):
    file_id = configured_id() if path is None else None
    if file_id:
        return read_remote(drive, file_id, key, spreadsheet_id, sheet_id)[0]
    return load_snapshot(key, spreadsheet_id, sheet_id, path=path)


def _media(key, spreadsheet_id, sheet_id, rows):
    from googleapiclient.http import MediaIoBaseUpload
    raw = json.dumps(signed_document(key, spreadsheet_id, sheet_id, rows),
                     ensure_ascii=True, separators=(',', ':')).encode('utf-8')
    return MediaIoBaseUpload(BytesIO(raw), mimetype='application/json', resumable=False)


def create_remote(drive, key, spreadsheet_id, sheet_id, rows):
    existing = drive.files().list(q=f"name = '{NAME}' and trashed = false and appProperties has {{ key='ke24_review_sheet' and value='{spreadsheet_id}' }}",
                                  fields='nextPageToken,files(id)', pageSize=100).execute()
    if existing.get('files') or existing.get('nextPageToken'):
        raise RuntimeError('Snapshot remoto ja existe ou pesquisa incompleta; nao criar duplicata.')
    result = drive.files().create(body={'name': NAME, 'mimeType': 'application/json',
                                       'appProperties': {'ke24_review_sheet': spreadsheet_id}},
        media_body=_media(key, spreadsheet_id, sheet_id, rows), fields='id').execute()
    file_id = result['id']
    print('Snapshot criado; ID: ' + file_id, flush=True)
    if read_remote(drive, file_id, key, spreadsheet_id, sheet_id)[0] != rows:
        raise RuntimeError('Criacao remota indeterminada; conferir Drive.')
    return file_id


def update_remote(drive, file_id, key, spreadsheet_id, sheet_id, rows, expected_version):
    if _meta(drive, file_id)['version'] != expected_version:
        raise RuntimeError('Snapshot remoto mudou; reconciliacao obrigatoria.')
    drive.files().update(fileId=file_id, media_body=_media(key, spreadsheet_id, sheet_id, rows),
                         fields='id').execute()
    if read_remote(drive, file_id, key, spreadsheet_id, sheet_id)[0] != rows:
        raise RuntimeError('Snapshot remoto nao confirmado.')


@contextmanager
def remote_writer(sheets, spreadsheet_id):
    """A unique metadata ID is allocated atomically by Sheets batchUpdate.

    All cooperating writers must use this lock. On uncertain failure retain it.
    """
    owner = uuid4().hex
    metadata = {'metadataId': LOCK_ID, 'metadataKey': LOCK_KEY, 'metadataValue': owner,
                'location': {'spreadsheet': True}, 'visibility': 'DOCUMENT'}
    api = sheets.spreadsheets()
    try:
        api.batchUpdate(spreadsheetId=spreadsheet_id, body={'requests': [
            {'createDeveloperMetadata': {'developerMetadata': metadata}}]}).execute()
    except Exception:
        raise RuntimeError('Lock remoto indisponivel ou indeterminado; nao publique. Confira metadados.') from None
    try:
        yield
    except BaseException:
        # A write may have happened. Never unlock automatically on failure.
        raise
    _release(api, spreadsheet_id, owner)


def _release(api, spreadsheet_id, owner):
    released = api.batchUpdate(spreadsheetId=spreadsheet_id, body={'requests': [
        {'deleteDeveloperMetadata': {'dataFilter': {'developerMetadataLookup': {
            'metadataId': LOCK_ID, 'metadataKey': LOCK_KEY, 'metadataValue': owner}}}}]}).execute()
    deleted = released.get('replies', [{}])[0].get('deleteDeveloperMetadata', {}).get('deletedDeveloperMetadata', [])
    if len(deleted) != 1 or deleted[0].get('metadataValue') != owner:
        raise RuntimeError('Liberacao do lock remoto nao confirmada; verificar manualmente.')


@contextmanager
def writer(sheets, spreadsheet_id, drive):
    with exclusive_review_writer():
        if configured_id():
            from src.review.ke24_review_google_sheets import verify_private_review_sheet
            verify_private_review_sheet(sheets, drive, spreadsheet_id)
            with remote_writer(sheets, spreadsheet_id):
                yield
        else:
            yield
