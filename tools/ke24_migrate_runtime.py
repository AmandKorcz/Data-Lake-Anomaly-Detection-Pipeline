"""Copy selected local artifacts without overwriting or contacting Google."""
import argparse
import shutil
from pathlib import Path
from src.config.ke24_runtime_paths import ROOT


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, default=Path.home() / "AppData/Local/KE24")
    p.add_argument("--write", action="store_true")
    p.add_argument("--reuse-own-tokens", action="store_true", help="Only for the same authorized user, never distribute")
    p.add_argument("--include-state", action="store_true", help="Only for the same environment and HMAC key")
    a = p.parse_args()
    pairs = {"ke24_alert_rules_experimental.json": "rules/ke24_alert_rules.json", "ke24_company_currency.json": "rules/ke24_company_currency.json", "secrets/ke24_hmac_dev.key": "secrets/ke24_hmac_dev.key", "review/company_aliases.json": "review/company_aliases.json", "oauth/oauth-client.json": "oauth/oauth-client.json"}
    if a.reuse_own_tokens:
        pairs.update({f"oauth/{n}": f"oauth/{n}" for n in ("drive-token.json", "drive-write-token.json")})
    if a.include_state:
        pairs["review/last_published_queue.json"] = "review/last_published_queue.json"
        for f in (a.source / "models/full").glob("*/manifest.json"):
            for name in ("manifest.json", "model.joblib"):
                rel = (f.parent / name).relative_to(a.source).as_posix()
                pairs[rel] = rel
    missing = 0
    for src, dst in pairs.items():
        source = a.source / src
        target = ROOT / "runtime" / dst
        if not source.is_file():
            print(f"[AUSENTE] {dst}"); missing += 1; continue
        if target.exists():
            print(f"[MANTIDO] {dst}"); continue
        if a.write:
            target.parent.mkdir(parents=True, exist_ok=True)
            with source.open("rb") as inp, target.open("xb") as out:
                shutil.copyfileobj(inp, out)
        print(f"[{'COPIADO' if a.write else 'PREVIA'}] {dst}")
    return int(bool(missing))


if __name__ == "__main__":
    raise SystemExit(main())
