from copy import deepcopy

from src.privacy.anonymize_ke24 import generate_token
from src.review.ke24_review_company_aliases import (
    alias_file_path,
    load_private_company_aliases,
)

def protect_company_rule_keys(rules, secret_key):

    # Valida a configuração recebida
    if not isinstance(rules, dict):
        raise ValueError(
            "A configuração das regras deve ser um dicionário."
        )

    if not isinstance(secret_key, bytes) or len(secret_key) < 32:
        raise ValueError(
            "A chave HMAC deve possuir pelo menos 32 bytes."
        )

    company_rules = rules.get("business_thresholds_by_company")

    if not isinstance(company_rules, dict) or not company_rules:
        raise ValueError(
            "As regras financeiras por empresa são inválidas."
        )

    # Preserva a configuração original
    protected_rules = deepcopy(rules)
    protected_companies = {}

    # Regras podem usar o código de origem ou o alias privado exibido nos
    # fluxos operacionais. O alias resolve para o mesmo token HMAC do dataset,
    # sem exigir que o código original seja copiado para o JSON de regras.
    aliases = {}
    if alias_file_path().is_file():
        token_to_label = load_private_company_aliases(secret_key)
        aliases = {
            label.strip().casefold(): token
            for token, label in token_to_label.items()
        }

    for company_code, thresholds in company_rules.items():
        # Valida o identificador
        if not isinstance(company_code, str) or not company_code.strip():
            raise ValueError(
                "Identificador de empresa inválido."
            )

        if not isinstance(thresholds, dict):
            raise ValueError(
                "Configuração financeira inválida."
            )

        # Utiliza o mesmo HMAC aplicado na ingestão
        source_token = generate_token(
            value=company_code,
            column="company_code",
            company=company_code,
            secret_key=secret_key,
        )
        # Prefer an exact source-code match when it exists; otherwise allow a
        # configured private alias such as NGAA to resolve to its source token.
        company_token = source_token
        if source_token not in aliases.values():
            company_token = aliases.get(company_code.strip().casefold(), source_token)

        # Impede duplicidade após normalização
        if company_token in protected_companies:
            raise ValueError(
                "Foram identificadas regras duplicadas "
                "após a tokenização."
            )

        protected_companies[company_token] = deepcopy(thresholds)

    # Substitui as chaves pelos identificadores protegidos
    protected_rules[
        "business_thresholds_by_company"
    ] = protected_companies

    return protected_rules
