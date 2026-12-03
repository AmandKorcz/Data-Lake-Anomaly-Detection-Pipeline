"""Profile exploratory KE24 alert-priority thresholds without publishing data.

This script reads the protected processed dataset from Google Drive, rebuilds
the current preview in memory, and prints aggregate quantiles only. It does not
write to Drive, Sheets, BigQuery, or the private rules file.
"""

from pathlib import Path
import sys

import pandas as pd
from googleapiclient.discovery import build

# Support direct execution as `python tools/profile_ke24_priority_thresholds.py`.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.ingestion.google_drive_client import authenticate
from src.pipeline.run_ke24_drive_alert_preview import (
    build_alert_preview_in_memory,
)
from src.pipeline.run_ke24_drive_features import (
    build_features_in_memory,
    load_verified_processed_dataframe,
)
from src.privacy.privacy_runtime import load_privacy_runtime
from src.review.ke24_review_company_aliases import load_private_company_aliases


COMPANY_CURRENCIES = {
    "NGAA": "EUR",
    "NGMX": "MXN",
    "NGMS": "MXN",
    "NGRU": "RUB",
}


def print_materiality_profile(materiality, secret_key):
    required = {"company_code", "currency", "total_absolute_value"}
    missing = required - set(materiality.columns)
    if missing:
        raise ValueError(
            "Campos ausentes no perfil de materialidade: "
            + ", ".join(sorted(missing))
        )

    # Reuse the repository's private company alias map. It is the same
    # HMAC-backed mapping used by the profitability/review flows.
    try:
        token_to_label = load_private_company_aliases(secret_key)
    except Exception as exc:
        print(
            "Não foi possível carregar o mapeamento privado de empresas "
            f"({type(exc).__name__}). Confira o arquivo local "
            "KE24/review/company_aliases.json."
        )
        return
    label_to_company = {
        str(label).strip().casefold(): company
        for company in COMPANY_CURRENCIES
        for label in (company, company.lower(), company.upper())
    }
    values = materiality.copy()
    values["total_absolute_value"] = pd.to_numeric(
        values["total_absolute_value"], errors="coerce"
    )
    values = values.dropna(
        subset=["company_code", "currency", "total_absolute_value"]
    )

    print("\nMaterialidade provisória por empresa/moeda (P75 e P95):")
    grouped = values.groupby(["company_code", "currency"], dropna=False)
    found = set()
    for (token, currency), group in grouped:
        label = token_to_label.get(str(token))
        company = label_to_company.get(str(label).strip().casefold()) if label else None
        if label is None:
            print(
                f"Token sem correspondência no mapeamento privado | moeda={currency} | "
                f"registros={len(group)}"
            )
            continue

        if company is not None:
            found.add(company)
        expected_currency = COMPANY_CURRENCIES.get(company) if company else None
        currency_note = ""
        if expected_currency and str(currency) != expected_currency:
            currency_note = f" | ATENÇÃO: moeda esperada {expected_currency}"

        p75 = group["total_absolute_value"].quantile(0.75)
        p95 = group["total_absolute_value"].quantile(0.95)
        threshold_note = ""
        if p95 <= p75:
            threshold_note = " | ATENÇÃO: P95 não supera P75"
        print(
            f"{company or 'Alias ' + str(label)} | {currency} | n={len(group)} | "
            f"materiality_medium_min(P75)={p75:.10g} | "
            f"materiality_high_min(P95)={p95:.10g}"
            f"{currency_note}{threshold_note}"
        )

    for company in COMPANY_CURRENCIES:
        if company not in found:
            print(f"{company} | sem correspondência exata do alias")


def main():
    print("KE24 - Perfil exploratório de limites de prioridade")
    print("Somente leitura; nenhuma regra ou dado será publicado.")

    policy, schema, secret_key = load_privacy_runtime()
    service = build(
        "drive", "v3", credentials=authenticate(), cache_discovery=False
    )
    processed = load_verified_processed_dataframe(service, policy, schema)
    dataset, feature_manifest, _ = build_features_in_memory(processed, policy)
    preview = build_alert_preview_in_memory(
        dataset, feature_manifest, policy
    )

    candidates = preview["candidates"]
    if candidates.empty:
        print("Nenhum candidato P95 foi encontrado.")
        return

    margins = pd.to_numeric(candidates["score_margin"], errors="coerce")
    margins = margins.dropna()
    margin_p50 = margins.quantile(0.50)
    margin_p90 = margins.quantile(0.90)
    print(f"\nCandidatos P95 analisados: {len(candidates)}")
    print("Margem do score nos candidatos:")
    print(
        f"  P50 (pretrained_margin_medium_min): "
        f"{margin_p50:.10g}"
    )
    print(
        f"  P90 (pretrained_margin_high_min): "
        f"{margin_p90:.10g}"
    )
    if margin_p90 <= margin_p50:
        print("  ATENÇÃO: P90 não supera P50; os cortes não são distintos.")
    print_materiality_profile(preview["materiality"], secret_key)

    print("\nEstabilidade: proposta provisória mantém os cortes 40 e 100.")
    print(
        "Esses percentis são exploratórios, não foram validados pela "
        "organização. Revise o relatório antes de inserir os valores no JSON."
    )


if __name__ == "__main__":
    main()
