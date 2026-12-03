import json
from copy import deepcopy

import pytest
from src.review import ke24_review_remote_snapshot as remote
from src.review import ke24_review_trusted_snapshot as local
from src.review import run_ke24_review_sheet as cli
from tools.ke24_review_remote_snapshot import validate_migration
from src.review.ke24_review_sheet import build_review_sheet_matrix
from test_ke24_review_google_sheets import FakeDrive, FakeSheets, Request, alerts, A, B

KEY = b'x' * 32
SID = 'sheet_example_012345'
FID = 'snapshot_example_012345'


def rows(ids=(A,)):
    return build_review_sheet_matrix(alerts(ids), [])


class Drive(FakeDrive):
    def __init__(self):
        super().__init__()
        self.doc = local.signed_document(KEY, SID, 7, rows())
        self.version = 1
        self.shared = False
        self.updates = 0

    def get(self, *, fileId, fields):
        if fileId != FID:
            return super().get(fileId=fileId, fields=fields)
        return Request(lambda: {'id': FID, 'name': remote.NAME, 'mimeType': 'application/json',
            'shared': self.shared, 'trashed': False, 'version': str(self.version),
            'capabilities': {'canEdit': True}})

    def get_media(self, *, fileId):
        assert fileId == FID
        return Request(lambda: json.dumps(self.doc).encode())

    def update(self, *, fileId, media_body, fields):
        def action():
            self.doc = deepcopy(media_body)
            self.version += 1
            self.updates += 1
            return {'id': FID}
        return Request(action)


class LockSheets:
    def __init__(self):
        self.lock = None

    def spreadsheets(self):
        return self

    def batchUpdate(self, *, spreadsheetId, body):
        def action():
            req = body['requests'][0]
            if 'createDeveloperMetadata' in req:
                if self.lock is not None:
                    raise ValueError('duplicate metadata ID')
                self.lock = req['createDeveloperMetadata']['developerMetadata']
                return {}
            lookup = req['deleteDeveloperMetadata']['dataFilter']['developerMetadataLookup']
            deleted = []
            if self.lock and all(self.lock.get(k) == v for k, v in lookup.items()):
                deleted.append(self.lock)
                self.lock = None
            return {'replies': [{'deleteDeveloperMetadata': {'deletedDeveloperMetadata': deleted}}]}
        return Request(action)


@pytest.fixture
def drive(monkeypatch):
    monkeypatch.setenv(remote.ENV, FID)
    monkeypatch.setattr(remote, '_media', local.signed_document)
    return Drive()


def test_two_installations_read_same_remote_and_publish_once(drive, monkeypatch):
    api = FakeSheets()
    api.matrix = rows()
    # Even if a local baseline is stale/unavailable, use the remote one.
    monkeypatch.setattr(remote, 'load_snapshot', lambda *a, **k: pytest.fail('local fallback'))
    assert cli.reconcile_queue(api, drive, SID, alerts((A, B)), key=KEY)['new_alerts'] == 1
    assert cli.reconcile_queue(api, drive, SID, alerts((A, B)), key=KEY, publish=True)['published']
    assert remote.read_baseline(drive, KEY, SID, 7) == rows((A, B))
    assert not cli.reconcile_queue(api, drive, SID, alerts((A, B)), key=KEY, publish=True)['published']
    assert drive.updates == api.appends == 1


def test_tampering_blocks_no_local_fallback(drive, monkeypatch):
    monkeypatch.setattr(remote, 'load_snapshot', lambda *a, **k: pytest.fail('local fallback'))
    drive.doc['signature'] = '0' * 64
    with pytest.raises(ValueError):
        remote.read_baseline(drive, KEY, SID, 7)


def test_shared_file_blocks(drive):
    drive.shared = True
    with pytest.raises(RuntimeError, match='privado'):
        remote.read_baseline(drive, KEY, SID, 7)


def test_version_change_blocks(drive):
    with pytest.raises(RuntimeError, match='mudou'):
        remote.update_remote(drive, FID, KEY, SID, 7, rows((A,B)), '0')
    assert drive.updates == 0


def test_concurrent_lock_blocks_and_releases():
    api = LockSheets()
    with remote.remote_writer(api, SID):
        with pytest.raises(RuntimeError, match='Lock remoto'):
            with remote.remote_writer(api, SID):
                pytest.fail('second writer')
        assert api.lock
    assert api.lock is None


def test_uncertain_failure_retains_remote_lock():
    api = LockSheets()
    with pytest.raises(ValueError):
        with remote.remote_writer(api, SID):
            raise ValueError('uncertain write')
    assert api.lock


def test_stale_migration_refused(tmp_path):
    api, drive = FakeSheets(), FakeDrive()
    api.matrix = rows((A, B))
    path = tmp_path / 'snapshot.json'
    local.save_snapshot(KEY, SID, 7, rows(), path=path)
    with pytest.raises(ValueError, match='manualmente'):
        validate_migration(api, drive, SID, alerts((A, B)), KEY, path)


def test_valid_migration_keeps_signed_baseline(tmp_path):
    api, drive = FakeSheets(), FakeDrive()
    api.matrix = rows()
    path = tmp_path / 'snapshot.json'
    local.save_snapshot(KEY, SID, 7, api.matrix, path=path)
    api.matrix[1][-1] = 'IN_REVIEW'
    assert validate_migration(api, drive, SID, alerts(), KEY, path) == (7, rows())


def test_snapshot_schema_tamper_detected(drive):
    drive.doc['schema_version'] = 2
    with pytest.raises(ValueError):
        remote.read_baseline(drive, KEY, SID, 7)


def test_read_retries_metadata_only_change(drive, monkeypatch):
    original = drive.get_media
    calls = []
    def changing_once(**kwargs):
        calls.append(1)
        if len(calls) == 1:
            drive.version += 1
        return original(**kwargs)
    monkeypatch.setattr(drive, 'get_media', changing_once)
    monkeypatch.setattr(remote.time, 'sleep', lambda _: None)
    assert remote.read_remote(drive, FID, KEY, SID, 7) == (rows(), '2')
    assert len(calls) == 2


def test_read_blocks_continuous_changes(drive, monkeypatch):
    original = drive.get_media
    def changing(**kwargs):
        drive.version += 1
        return original(**kwargs)
    monkeypatch.setattr(drive, 'get_media', changing)
    monkeypatch.setattr(remote.time, 'sleep', lambda _: None)
    with pytest.raises(RuntimeError, match='mudou'):
        remote.read_remote(drive, FID, KEY, SID, 7)


@pytest.mark.parametrize('result', [{'files': []}, {'files': [{'id': FID}, {'id': 'other'}]},
                                     {'files': [{'id': FID}], 'incompleteSearch': True}])
def test_discovery_fails_closed(drive, monkeypatch, result):
    monkeypatch.setattr(drive, 'list', lambda **kwargs: Request(lambda: result), raising=False)
    with pytest.raises(RuntimeError):
        remote.discover_remote(drive, SID)


def test_discovery_unique_private(drive, monkeypatch):
    monkeypatch.setattr(drive, 'list', lambda **kwargs: Request(lambda: {'files': [{'id': FID}]}), raising=False)
    assert remote.discover_remote(drive, SID) == FID


def test_recovery_only_releases_matching_owner(monkeypatch):
    api = LockSheets()
    with pytest.raises(ValueError):
        with remote.remote_writer(api, SID):
            raise ValueError('uncertain')
    monkeypatch.setattr(api, 'developerMetadata', lambda: api, raising=False)
    monkeypatch.setattr(api, 'get', lambda **kwargs: Request(lambda: deepcopy(api.lock)), raising=False)
    owner = api.lock['metadataValue']
    with pytest.raises(RuntimeError, match='mudou'):
        remote.release_recovered_lock(api, SID, '0' * 32)
    assert api.lock
    remote.release_recovered_lock(api, SID, owner)
    assert api.lock is None


def test_configured_id_from_repository_config(monkeypatch):
    import dotenv
    monkeypatch.delenv(remote.ENV, raising=False)
    monkeypatch.setattr(dotenv, 'dotenv_values', lambda path: {remote.ENV: FID})
    assert remote.configured_id() == FID
    monkeypatch.setenv(remote.ENV, 'another_snapshot_123')
    assert remote.configured_id() == 'another_snapshot_123'
