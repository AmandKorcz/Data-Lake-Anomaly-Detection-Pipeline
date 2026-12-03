from __future__ import annotations

import os
from pathlib import Path
import secrets

import numpy as np
import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = PROJECT_ROOT / "data" / "raw"
PROCESSED_FILE = PROJECT_ROOT / "data" / "processed" / "ke24_processed.parquet"
OUTPUT_FILE = PROJECT_ROOT / "data" / "curated" / "ke24_local_anomaly_results.csv"
MIN_GROUP_SIZE = 20
RANDOM_STATE = 42
SEPARATOR = "-" * 72

# Local secrets are kept in the Git-ignored runtime directory.
os.environ["KE24_LOCAL_RUNTIME"] = "1"

from src.features import build_ke24_ml_features as features
from src.ingestion import prepare_ke24 as ingestion
from src.ml import prepare_ke24_training_matrix as training
from src.ml.ke24_grouped_model_runtime import (
    score_new_records,
    train_grouped_models,
)
from src.privacy.privacy_runtime import load_privacy_runtime
from src.privacy.validate_protected_dataset import validate_protected_dataset
from src.processing import prepare_ke24_processed as processing
from src.quality import validate_ke24 as quality


def print_phase(number: int, title: str) -> None:
    print(f"\n{SEPARATOR}")
    print(f"ETAPA {number}/6 — {title}")
    print(SEPARATOR)


def ensure_local_hmac_key() -> Path:
    """Create a local pseudonymization key on first run; never overwrite it."""
    configured = os.environ.get("KE24_HMAC_KEY_FILE")
    if configured:
        key_path = Path(os.path.expandvars(configured)).expanduser()
        if not key_path.is_absolute():
            key_path = PROJECT_ROOT / key_path
        if not key_path.is_file():
            raise FileNotFoundError(
                "KE24_HMAC_KEY_FILE está configurada, mas o arquivo não existe."
            )
        return key_path.resolve()

    key_path = PROJECT_ROOT / "runtime" / "secrets" / "ke24_hmac_dev.key"
    os.environ["KE24_HMAC_KEY_FILE"] = str(key_path)
    if not key_path.exists():
        key_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            descriptor = os.open(
                key_path,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                0o600,
            )
        except FileExistsError:
            pass
        else:
            with os.fdopen(descriptor, "w", encoding="ascii") as handle:
                handle.write(secrets.token_hex(32))
    return key_path


def build_local_feature_dataset(processed: pd.DataFrame):
    missing_context = set(features.CONTEXT_COLUMNS) - set(processed.columns)
    if missing_context:
        raise ValueError("Colunas de contexto necessárias ao modelo ausentes.")

    train_context, validation_context = training.split_temporal_by_group(
        processed,
        min_train_records=MIN_GROUP_SIZE,
    )
    measure_columns = features.get_measure_columns(processed)
    train_measures = features.prepare_measure_matrix(
        train_context,
        measure_columns,
    )
    active_measures, _ = features.select_active_measures(train_measures)
    measures = features.prepare_measure_matrix(processed, measure_columns)
    engineered = features.build_engineered_features(measures)

    dataset = pd.concat(
        [
            processed[features.CONTEXT_COLUMNS].reset_index(drop=True),
            measures[active_measures].reset_index(drop=True),
            engineered.reset_index(drop=True),
        ],
        axis=1,
    )
    engineered_columns = list(engineered.columns)
    features.validate_output(processed, dataset, engineered_columns)
    manifest = features.build_feature_manifest(
        measure_columns,
        active_measures,
        engineered_columns,
    )
    return dataset, manifest, len(train_context), len(validation_context)


def run_local_model(dataset: pd.DataFrame, manifest: pd.DataFrame):
    train_context, validation_context = training.split_temporal_by_group(
        dataset,
        min_train_records=MIN_GROUP_SIZE,
    )
    selected_features = training.get_selected_features(manifest)
    candidate_matrix = training.build_training_matrix(
        train_context,
        selected_features,
    )
    profile = training.build_feature_profile(candidate_matrix)
    constant_features = profile.loc[profile["is_constant"], "feature"].tolist()
    model_features = [
        feature for feature in selected_features
        if feature not in set(constant_features)
    ]
    train_matrix = candidate_matrix[model_features].reset_index(drop=True)

    if train_matrix.empty or not len(train_matrix.columns):
        raise ValueError("Não há features variáveis suficientes para treinar o modelo.")

    group_sizes = train_context.groupby(
        ["company_code", "currency"],
        dropna=False,
    ).size()
    if group_sizes.empty or (group_sizes < MIN_GROUP_SIZE).any():
        raise ValueError(
            "O treino local precisa de pelo menos 20 registros por grupo empresa/moeda."
        )

    model = train_grouped_models(
        training_matrix=train_matrix,
        training_context=train_context,
        min_group_size=MIN_GROUP_SIZE,
        random_state=RANDOM_STATE,
    )
    validation_matrix = training.build_training_matrix(
        validation_context,
        model_features,
    ).reset_index(drop=True)
    scores = score_new_records(
        trained=model,
        new_matrix=validation_matrix,
        new_context=validation_context,
    )

    if (
        len(scores) != len(validation_context)
        or scores.isna().any().any()
        or not np.isfinite(scores["anomaly_score"].to_numpy(dtype=float)).all()
    ):
        raise RuntimeError("A saída do modelo local contém resultados inconsistentes.")

    results = pd.concat(
        [validation_context[features.CONTEXT_COLUMNS].reset_index(drop=True), scores],
        axis=1,
    )
    return results, model, len(constant_features), len(train_context)


def main() -> int:
    print(SEPARATOR)
    print("KE24 — EXECUÇÃO LOCAL A PARTIR DE data/raw")
    print(SEPARATOR)
    ensure_local_hmac_key()

    input_files = sorted(
        path
        for path in RAW_DIR.glob("*.xlsx")
        if path.is_file() and not path.name.startswith("~$")
    )
    if not input_files:
        raise FileNotFoundError(
            "Nenhum arquivo .xlsx encontrado em data/raw. Adicione o Excel KE24 e tente novamente."
        )

    print(f"Arquivos Excel encontrados: {len(input_files)}")
    print_phase(1, "Ingestão local e pseudonimização")
    ingestion.main()

    print_phase(2, "Validação de qualidade")
    quality.main()

    print_phase(3, "Geração da camada processed")
    processing.main()

    print_phase(4, "Engenharia de atributos")
    policy, _, _ = load_privacy_runtime()
    processed = pd.read_parquet(PROCESSED_FILE)
    validate_protected_dataset(processed, policy, require_all_columns=True)
    dataset, manifest, train_rows, validation_rows = build_local_feature_dataset(processed)
    print(f"Features geradas para {len(dataset)} registros.")
    print("Seleção de medidas feita somente com os períodos de treino.")

    print_phase(5, "Treinamento temporal do Isolation Forest")
    print(f"Registros usados no treino: {train_rows}")
    print(f"Registros reservados para detecção: {validation_rows}")
    results, model, constant_count, _ = run_local_model(dataset, manifest)
    print(f"Modelos treinados por grupo empresa/moeda: {len(model.models)}")
    print(f"Features constantes removidas do treino: {constant_count}")

    print_phase(6, "Detecção no período reservado e exportação")

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    results.to_csv(OUTPUT_FILE, index=False, encoding="utf-8-sig")

    automatic_count = int(results["anomaly_flag_auto"].sum())
    p95_count = int(results["reference_p95_flag"].sum())
    print(f"\n{SEPARATOR}")
    print("RESUMO DA EXECUÇÃO LOCAL")
    print(SEPARATOR)
    print(f"Registros de treino: {train_rows}")
    print(f"Registros analisados no período reservado: {len(results)}")
    print(f"Anomalias sinalizadas pelo Isolation Forest: {automatic_count}")
    print(f"Registros acima do percentil 95 do treino: {p95_count}")
    print(f"Resultado detalhado: {OUTPUT_FILE.relative_to(PROJECT_ROOT)}")
    print("Treino e detecção usam somente os Excel desta execução; nenhum histórico externo é consultado.")
    print("Os sinais não representam precisão, recall ou confirmação de fraude.")
    print(SEPARATOR)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
