# Configuração e execução

## 1. Pré-requisitos

- Python com ambiente virtual e dependências de `requirements.txt`.
- Git para clonar e atualizar o repositório.
- Conta Google autorizada para ler os arquivos KE24 do Drive.
- Credenciais OAuth apropriadas para operações de leitura e de escrita no Drive/Sheets.
- Google Cloud com acesso autorizado ao projeto/dataset do BigQuery.
- Docker e Docker Compose para a operação pelo Airflow.
- Pasta de trabalho e arquivos de configuração locais protegidos, sem publicação de segredos.

O container Airflow usa imagem base **`apache/airflow:3.4.0`**, runtime Python dedicado em `/opt/ke24-venv` e PostgreSQL 16 no Compose.

## 2. Instalação local

```powershell
# Windows PowerShell — na pasta do projeto
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# Executar testes automatizados
python -m pytest -q
```

Os testes não substituem a validação de permissões, fontes de dados e reconciliação das publicações reais.

## 3. Configuração de IDs Google

O arquivo local `config/.env` é lido por `src/config/ke24_local_settings.py` e pode conter os seguintes IDs, **sem aspas adicionais**:

```dotenv
# Exemplos de NOMES de variáveis. Substitua pelos IDs reais em arquivo privado.
KE24_DRIVE_RAW_FOLDER_ID=COLOQUE_ID_DA_PASTA_RAW
KE24_DRIVE_PROCESSED_FOLDER_ID=COLOQUE_ID_DA_PASTA_PROCESSED
KE24_DRIVE_ALERTS_FOLDER_ID=COLOQUE_ID_DA_PASTA_ALERTS
KE24_REVIEW_SPREADSHEET_ID=COLOQUE_ID_DA_PLANILHA_DE_REVISAO
KE24_LOOKER_SPREADSHEET_ID=COLOQUE_ID_DA_PLANILHA_DE_ALERTAS
KE24_PROFITABILITY_SPREADSHEET_ID=COLOQUE_ID_DA_PLANILHA_DE_RENTABILIDADE
```

Os IDs das pastas e planilhas devem ser distintos nos grupos exigidos pelo validador. Esse arquivo contém referências a recursos privados: **não versionar `config/.env`**.

## 4. OAuth e credenciais

O código `src/ingestion/google_drive_client.py` espera credenciais OAuth em um diretório local KE24:

```text
AppData/Local/KE24/oauth/
├── oauth-client.json
├── drive-token.json
└── drive-write-token.json
```

- `drive-token.json`: token OAuth de leitura (`drive.readonly`).
- `drive-write-token.json`: token OAuth com permissão de escrita (`drive`).
- `oauth-client.json`: configuração do cliente OAuth.

Tokens são criados/atualizados pelo fluxo de autenticação interativa local. Para executar em container sem interação, é necessário fornecer **tokens válidos já autorizados** no diretório montado. Se o escopo de escrita foi alterado, o token antigo pode exigir novo consentimento.

**BigQuery:** o Compose configura `GOOGLE_APPLICATION_CREDENTIALS=/run/secrets/google-adc.json`, arquivo de credenciais local montado em modo somente leitura. Não publicar o JSON no GitHub.

## 5. Configuração do Airflow

O `airflow/compose.yaml` exige um arquivo local `airflow/.env` com valores como:

```dotenv
AIRFLOW_POSTGRES_PASSWORD=DEFINA_UMA_SENHA_FORTE
KE24_DRIVE_RAW_FOLDER_ID=ID_DA_PASTA_RAW
KE24_OAUTH_HOST_DIR=CAMINHO_ABSOLUTO_PARA_OAUTH_NO_HOST
KE24_HMAC_HOST_FILE=CAMINHO_ABSOLUTO_PARA_A_CHAVE_HMAC_NO_HOST
KE24_REVIEW_HOST_DIR=CAMINHO_ABSOLUTO_PARA_REVISAO_NO_HOST
GOOGLE_APPLICATION_CREDENTIALS_HOST_FILE=CAMINHO_ABSOLUTO_PARA_CREDENCIAL_GCP_NO_HOST
```

Os campos `*_HOST_DIR` e `*_HOST_FILE` apontam para caminhos **na máquina que executa o Docker**, não dentro do container. O Compose também utiliza um volume externo chamado `ke24-airflow-auth` para a autenticação do Airflow. Se ainda não existir:

```powershell
docker volume create ke24-airflow-auth
```

A configuração HMAC também é montada como arquivo somente leitura dentro do serviço, com caminho interno `/run/secrets/ke24_hmac_key`.

## 6. Inicialização do Airflow

```powershell
# Construir e iniciar os serviços
docker compose --env-file airflow/.env -f airflow/compose.yaml up -d --build

# Consultar contêineres
docker compose --env-file airflow/.env -f airflow/compose.yaml ps

# Acompanhar o Airflow
docker compose --env-file airflow/.env -f airflow/compose.yaml logs -f airflow
```

Acesse `http://127.0.0.1:8080` e localize a DAG `ke24_anomaly_detection_pipeline`. A forma de autenticar na interface depende da configuração de usuários/senhas no Airflow instalado.

## 7. Fluxos disponíveis

### Prévia local do pipeline completo

```powershell
python -m tools.ke24_full_flow --preview
```

Executa as verificações do orquestrador em modo somente leitura para publicações externas.

### Execução assistida local

```powershell
python -m tools.ke24_full_flow --guided
```

Permite publicações **com confirmações explícitas** no terminal. Inspecione os destinos e tenha atenção especial a uma possível substituição do snapshot do BigQuery.

### Fluxo pelo Airflow

Inicie manualmente a DAG, aguarde o preflight e escolha **Somente previa** ou **Publicar lote** no pedido de aprovação. Uma seleção de publicação autoriza o processamento e as gravações incluídas no escopo do fluxo.

### Conferência de fontes isoladas

```powershell
# Prévia da camada processed do Drive
python -m src.pipeline.run_ke24_drive_ingestion

# Prévia da tabela BigQuery (sem escrita)
python -m src.pipeline.run_ke24_bigquery_processed

# Prévia da planilha de rentabilidade (sem escrita)
python -m src.pipeline.run_ke24_profitability_sheet

# Prévia do Google Sheets de alertas / Looker
python -m src.pipeline.run_ke24_drive_looker_sync
```

## 8. Diagnóstico rápido

| Sintoma | Primeiro ponto a verificar |
|---|---|
| DAG não aparece | Montagem de `airflow/dags`, logs do Airflow e compatibilidade da DAG |
| Falha de OAuth | Validade do token, escopos e montagem de `KE24_OAUTH_HOST_DIR` |
| BigQuery não recebe dados | Etapa de publicação, permissões GCP, projeto/região, logs e reconciliação |
| `ke24_processed` atualizou, mas a planilha não | `KE24_PROFITABILITY_SPREADSHEET_ID`, etapa de sync, SQL, aliases privados e permissões Sheets |
| Looker Studio sem dados | Fonte/aba efetivamente conectada, atualização da planilha e filtros da página |
| Alertas repetidos | Histórico, estados de revisão, regras de recorrência e reconciliação |
| Execução falhou após gravar | Conferir os dados remotos **antes** de tentar novamente |

Os logs do Airflow registram a última etapa interna e trechos de stdout/stderr quando há falha. Antes de compartilhar arquivos de log, revise se contêm informações internas da organização.

## 9. Segurança e boas práticas

1. Não publicar `config/.env`, `airflow/.env`, arquivos OAuth, chave HMAC, credenciais GCP ou planilhas privadas.
2. Priorizar execução de prévia antes de qualquer publicação.
3. Usar permissões mínimas nos recursos de produção e controlar acesso ao Airflow.
4. Confirmar a reconciliação de contagens e registros no Drive, BigQuery e Sheets.
5. Não assumir que sucesso no Airflow garante atualização de todos os dashboards; verificar a fonte de dados vinculada.
6. Registrar versão de código, data da execução e alterações de regra para facilitar auditoria.

## 10. Referências

- [Arquitetura](arquitetura.md)
- [Airflow](airflow.md)
- [Processamento](processamento-dados.md)
- [Alertas e dashboards](alertas-dashboard.md)
