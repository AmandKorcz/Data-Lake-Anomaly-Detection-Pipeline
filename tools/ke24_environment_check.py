"""Local, read-only checks. Never prints credentials or file paths."""
import argparse
import importlib.util
import os
from pathlib import Path
import shutil
import sys
from src.config.ke24_runtime_paths import runtime_root, local_default, resolve_path

ROOT = Path(__file__).resolve().parents[1]
MODULES = ('dotenv', 'pandas', 'numpy', 'sklearn', 'openpyxl', 'pyarrow',
           'google.cloud.bigquery', 'google.cloud.storage', 'googleapiclient', 'google_auth_oauthlib')


def available(name):
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--airflow', action='store_true')
    parser.add_argument('--synthetic', action='store_true')
    args = parser.parse_args(argv)
    failures = []
    def check(name, ok):
        print(f'[{"OK" if ok else "PENDENTE"}] {name}')
        if not ok:
            failures.append(name)
    for name in MODULES[:6] if args.synthetic else MODULES:
        check(name, available(name))
    if not args.synthetic and available('dotenv'):
        from dotenv import dotenv_values
        config = dotenv_values(ROOT / 'config/.env')
        airflow = dotenv_values(ROOT / 'airflow/.env')
        if (ROOT / 'airflow/.local.env').is_file():
            airflow.update(dotenv_values(ROOT / 'airflow/.local.env'))
        local = dotenv_values(ROOT / '.env')
        for key in ('KE24_DRIVE_RAW_FOLDER_ID', 'KE24_DRIVE_PROCESSED_FOLDER_ID', 'KE24_DRIVE_ALERTS_FOLDER_ID', 'KE24_REVIEW_SPREADSHEET_ID', 'KE24_PROFITABILITY_SPREADSHEET_ID'):
            check(key, bool(config.get(key) or os.getenv(key)))
        def file_check(key, value, directory=False):
            p = resolve_path(value) if value else None
            check(key, bool(p and (p.is_dir() if directory else p.is_file())))
        if args.airflow:
            check('Docker CLI', bool(shutil.which('docker')))
            for key in ('KE24_HMAC_HOST_FILE', 'GOOGLE_APPLICATION_CREDENTIALS_HOST_FILE', 'KE24_ALERT_RULES_HOST_FILE', 'KE24_COMPANY_CURRENCY_HOST_FILE'):
                file_check(key, os.getenv(key) or airflow.get(key))
            for key in ('KE24_OAUTH_HOST_DIR', 'KE24_REVIEW_HOST_DIR'):
                file_check(key, os.getenv(key) or airflow.get(key), True)
            oauth = os.getenv('KE24_OAUTH_HOST_DIR') or airflow.get('KE24_OAUTH_HOST_DIR')
            review = os.getenv('KE24_REVIEW_HOST_DIR') or airflow.get('KE24_REVIEW_HOST_DIR')
            check('AIRFLOW_POSTGRES_PASSWORD', bool(os.getenv('AIRFLOW_POSTGRES_PASSWORD') or airflow.get('AIRFLOW_POSTGRES_PASSWORD')))
        else:
            for key, relative in {'KE24_HMAC_KEY_FILE': 'secrets/ke24_hmac_dev.key', 'KE24_ALERT_RULES_FILE': 'rules/ke24_alert_rules.json', 'KE24_COMPANY_CURRENCY_RULES_FILE': 'rules/ke24_company_currency.json'}.items():
                file_check(key, os.getenv(key) if key in os.environ else (config if key.endswith('CURRENCY_RULES_FILE') else local).get(key) or local_default(relative))
            oauth = str(runtime_root() / 'oauth')
            review = str(runtime_root() / 'review')
            check('Google ADC (arquivo explícito ou configuração padrão)', bool(os.getenv('GOOGLE_APPLICATION_CREDENTIALS') and Path(os.environ['GOOGLE_APPLICATION_CREDENTIALS']).is_file() or (Path.home() / '.config/gcloud/application_default_credentials.json').is_file() or (Path(os.getenv('APPDATA', str(Path.home()))) / 'gcloud/application_default_credentials.json').is_file()))
        for name in ('oauth-client.json', 'drive-token.json', 'drive-write-token.json'):
            check(name, bool(oauth and (Path(os.path.expandvars(oauth)).expanduser() / name).is_file()))
        check('company_aliases.json', bool(review and (Path(os.path.expandvars(review)).expanduser() / 'company_aliases.json').is_file()))
    print(f'Pendencias locais: {len(failures)}. Nenhuma conexao ou publicacao realizada.')
    return int(bool(failures))


if __name__ == '__main__':
    sys.exit(main())
