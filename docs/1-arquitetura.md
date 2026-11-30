# Arquitetura do sistema

## 1. Visão geral

A solução combina ingestão incremental de extrações KE24, validação de dados, proteção de identificadores, processamento em Python, detecção de anomalias, revisão humana e publicação de dados analíticos. O **Google Drive** concentra arquivos de origem e artefatos do pipeline; o **BigQuery** disponibiliza o snapshot processed para consultas financeiras; o **Google Sheets** é usado para revisão de alertas e para a base de rentabilidade consumida por dashboards.

A orquestração de ponta a ponta é realizada pela DAG `ke24_anomaly_detection_pipeline`, com execução manual, pré-validação e aprovação humana antes da publicação.

## 2. Fluxo lógico

```mermaid
flowchart LR
  subgraph Origem
    A[SAP KE24 / XLSX no Drive]
  end
  subgraph Pipeline
    B[Leitura e seleção incremental]
    C[Qualidade + política de privacidade]
    D[Processed / Parquet + manifesto]
    E[Features + Isolation Forest]
    F[Histórico de alertas]
  end
  subgraph Consumo
    G[Fila e contexto de revisão / Sheets]
    H[BigQuery / ke24_processed]
    I[SQL de rentabilidade]
    J[KE24 - Rentabilidade / Sheets]
    K[Looker Studio]
  end
  A --> B --> C --> D
  D --> E --> F --> G --> K
  D --> H --> I --> J --> K
```

O **Airflow** coordena a execução dessas etapas por intermédio do orquestrador Python `tools/ke24_full_flow.py`. Ele não substitui as regras de qualidade, anonimização ou persistência implementadas nos módulos `src/`.

## 3. Componentes e responsabilidades

| Componente | Responsabilidade | Referências no código |
|---|---|---|
| Extração KE24 | Fonte XLSX com os registros de rentabilidade | `src/ingestion/google_drive_client.py`, `src/ingestion/prepare_ke24.py` |
| Qualidade | Validar contrato, campos e medidas da entrada | `src/quality/validate_ke24.py`, `config/ke24_schema.json`, `config/ke24_quality_rules.json` |
| Privacidade | Aplicar tokenização e validar os dados protegidos | `src/privacy/`, `config/ke24_privacy_policy.json` |
| Processed | Normalizar os dados, derivar competência e publicar lotes/manifestos | `src/processing/prepare_ke24_processed.py`, `src/pipeline/run_ke24_drive_ingestion.py` |
| Machine Learning | Preparar features, executar modelos e selecionar candidatos | `src/features/`, `src/ml/`, `src/pipeline/run_ke24_drive_alert_preview.py` |
| Histórico de alertas | Persistir alertas novos e verificar recorrência | `src/pipeline/run_ke24_drive_alert_persistence.py`, `src/loading/ke24_drive_alert_history.py` |
| Revisão humana | Sincronizar fila, classificações e contexto sem apagar decisões anteriores | `src/review/` |
| Snapshot analítico | Atualizar e reconciliar a tabela BigQuery `ke24_processed` | `src/pipeline/run_ke24_bigquery_processed.py` |
| Rentabilidade | Executar SQL agregado e sincronizar planilha dedicada | `sql/ke24_rentabilidade_previa.sql`, `src/pipeline/run_ke24_profitability_sheet.py` |
| Orquestração | Realizar preflight, coletar aprovação e registrar falhas | `airflow/dags/ke24_pipeline.py`, `tools/ke24_full_flow.py` |

## 4. Armazenamento e separação de responsabilidades

- **Drive/raw:** arquivos XLSX de origem.
- **Drive/processed:** arquivos processados e manifesto, usados como referência para o fluxo incremental.
- **Drive/alerts:** histórico de alertas protegidos e seus controles de persistência.
- **BigQuery:** tabela `datalake-pipeline.profitability_data.ke24_processed`, construída como snapshot completo do processed validado. Região configurada: `southamerica-east1`.
- **Sheets/revisão:** fila de investigação e contexto dos alertas, com preservação da classificação humana.
- **Sheets/rentabilidade:** planilha `KE24 - Rentabilidade`, aba `rentabilidade_ke24`, alimentada a partir da consulta ao BigQuery.
- **Looker Studio:** camada visual de consumo. A atualização dos gráficos depende das fontes de dados vinculadas a cada relatório.

## 5. Características de confiabilidade

1. **Controle de incremento:** manifesto de arquivos e verificação de novos lotes para não republicar extrações já conhecidas.
2. **Proteção dos dados:** identificadores sensíveis tokenizados antes de destinos analíticos.
3. **Rastreabilidade:** metadados técnicos de origem e verificações de quantidade.
4. **Segregação entre leitura e escrita:** etapas de prévia e publicações explícitas.
5. **Aprovação humana:** a DAG apresenta o lote e exige decisão de publicação.
6. **Reconciliação:** compara contagens entre processed/BigQuery, histórico/fila/contexto e planilhas.
7. **Falha conservadora:** quando o estado remoto é incerto, o fluxo interrompe e orienta verificação antes de nova execução.

## 6. Diagramas acadêmicos existentes

O repositório já contém artefatos C4 em `docs/images/C4/`:

- `C4_Nivel_1_Contexto.png`
- `C4_Nivel_2_Containers.png`
- `C4_Nivel_3_Componentes_MotorML.png`

Esses diagramas fazem parte da documentação original. Recomenda-se revisá-los para representar explicitamente o Airflow, o BigQuery `ke24_processed` e a planilha de rentabilidade, evitando conflito entre a arquitetura planejada no RFC e a implementação atual.

## 7. Limite da solução

O pipeline **não** lança documentos no SAP, **não** substitui a consolidação oficial e **não** decide sozinho se uma anomalia representa erro de negócio. A etapa de revisão humana permanece necessária.
