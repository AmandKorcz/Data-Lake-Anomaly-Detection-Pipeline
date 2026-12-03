"""Migrate a valid signed baseline once; never adopt arbitrary sheet contents."""
import argparse
from pathlib import Path

from src.review.ke24_review_remote_snapshot import configured_id, create_remote, read_remote, remote_writer, discover_remote, recovery_lock, release_recovered_lock
from src.review.ke24_review_trusted_snapshot import load_snapshot, snapshot_path
from src.review.ke24_review_google_sheets import (
    get_spreadsheet_id, verify_private_review_sheet, read_review_sheet_matrix,
)
from src.review.ke24_review_sync import plan_review_sheet_sync
from src.review.ke24_review_sheet import validate_review_sheet_matrix


def validate_migration(sheets, drive, sid, history, key, path):
    tab = verify_private_review_sheet(sheets, drive, sid)
    rows = load_snapshot(key, sid, tab, path=path)
    observed = read_review_sheet_matrix(sheets, sid)
    plan = plan_review_sheet_sync(history, [], observed, trusted_snapshot=rows)
    if (plan.new_alert_count or plan.classification_updates
            or validate_review_sheet_matrix(plan.desired_matrix) != validate_review_sheet_matrix(observed)):
        raise RuntimeError('Snapshot, historico ou fila defasados; migracao bloqueada.')
    return tab, rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument('--preview', action='store_true')
    modes.add_argument('--publish', action='store_true')
    modes.add_argument('--check', action='store_true')
    modes.add_argument('--discover', action='store_true', help='Valida e retorna ID remoto')
    modes.add_argument('--recover-lock', action='store_true', help='Somente apos interromper todos os escritores')
    parser.add_argument('--snapshot', type=Path)
    args = parser.parse_args(argv)
    from src.review.run_ke24_review_sheet import _services
    from src.loading.ke24_drive_alert_history import load_alert_history_state
    sheets, drive, policy, key, _ = _services()
    sid = get_spreadsheet_id()
    history = load_alert_history_state(drive, policy).history
    if args.check or args.discover or args.recover_lock:
        file_id = configured_id() or discover_remote(drive, sid)
        tab = verify_private_review_sheet(sheets, drive, sid)
        rows, _ = read_remote(drive, file_id, key, sid, tab)
        plan = plan_review_sheet_sync(history, [], read_review_sheet_matrix(sheets, sid), trusted_snapshot=rows)
        if not args.discover and (plan.new_alert_count or plan.classification_updates):
            raise RuntimeError('Fila defasada; reconciliacao necessaria.')
        if args.recover_lock:
            owner = recovery_lock(sheets, sid)
            if input('Pare TODAS as execucoes, inclusive Airflow. Digite RECUPERAR: ') != 'RECUPERAR':
                return 1
            # Revalidate against the original signed local baseline, never adopt Sheet contents.
            fresh_history = load_alert_history_state(drive, policy).history
            if validate_migration(sheets, drive, sid, fresh_history, key, args.snapshot or snapshot_path()) != (tab, rows):
                raise RuntimeError('Baseline local e remoto divergem; lock mantido.')
            if read_remote(drive, file_id, key, sid, tab)[0] != rows:
                raise RuntimeError('Snapshot remoto mudou; lock mantido.')
            release_recovered_lock(sheets, sid, owner)
            print('LOCK RECUPERADO')
        if args.discover:
            print('KE24_REVIEW_SNAPSHOT_FILE_ID=' + file_id)
        else:
            print(f'SNAPSHOT REMOTO APROVADO | Alertas: {len(rows)-1}')
        return 0
    if configured_id():
        raise RuntimeError('Snapshot remoto ja configurado; use --check.')
    path = args.snapshot or snapshot_path()
    tab, rows = validate_migration(sheets, drive, sid, history, key, path)
    print(f'SNAPSHOT LOCAL APROVADO | Alertas: {len(rows)-1}')
    if args.preview:
        return 0
    if input('Digite MIGRAR para criar arquivo privado no Drive: ') != 'MIGRAR':
        return 1
    with remote_writer(sheets, sid):
        if validate_migration(sheets, drive, sid, load_alert_history_state(drive, policy).history, key, path) != (tab, rows):
            raise RuntimeError('Estado mudou; migracao bloqueada.')
        file_id = create_remote(drive, key, sid, tab, rows)
    print('Configure KE24_REVIEW_SNAPSHOT_FILE_ID=' + file_id)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
