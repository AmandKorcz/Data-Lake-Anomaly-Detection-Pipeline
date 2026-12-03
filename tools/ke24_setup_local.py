import argparse
import os
from pathlib import Path
import secrets

ROOT = Path(__file__).resolve().parents[1]


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--private-dir', type=Path, default=Path.home() / 'AppData/Local/KE24')
    p.add_argument('--write', action='store_true', help='Create airflow/.local.env; never overwrite')
    a = p.parse_args(argv)
    base = a.private_dir.expanduser().resolve()
    if base.is_relative_to(ROOT):
        p.error('Private directory must be outside the repository.')
    from dotenv import dotenv_values
    config = dotenv_values(ROOT / 'config/.env')
    target = ROOT / 'airflow/.local.env'
    values = {
        'KE24_HMAC_HOST_FILE': base / 'hmac.key',
        'KE24_OAUTH_HOST_DIR': base / 'oauth',
        'KE24_REVIEW_HOST_DIR': base / 'review',
        'GOOGLE_APPLICATION_CREDENTIALS_HOST_FILE': base / 'google-adc.json',
        'KE24_ALERT_RULES_HOST_FILE': base / 'alert_rules.json',
        'KE24_COMPANY_CURRENCY_HOST_FILE': base / 'company_currency.json',
        'KE24_DRIVE_RAW_FOLDER_ID': config.get('KE24_DRIVE_RAW_FOLDER_ID') or '',
        'AIRFLOW_POSTGRES_PASSWORD': secrets.token_hex(24),
    }
    if not a.write:
        print('Preview only. Use --write to create airflow/.local.env, then adjust file names locally.')
        return 0
    try:
        with os.fdopen(os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'w', encoding='utf-8') as f:
            for key, value in values.items():
                value = value.as_posix() if isinstance(value, Path) else value
                f.write(key + "='" + value.replace('\\', '\\\\').replace("'", "\\'") + "'\n")
    except FileExistsError:
        p.error('airflow/.local.env already exists; edit locally.')
    print('Created airflow/.local.env. Adjust private file names before running. No private files copied.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
