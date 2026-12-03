# Orquestração com Apache Airflow

## 1. Papel do Airflow

O Apache Airflow coordena a execução do pipeline KE24 e centraliza os registros de execução. A DAG principal utiliza **Airflow 3.4.0**, com infraestrutura Docker Compose, PostgreSQL 16 para metadados e `LocalExecutor`.

**DAG principal:** `ke24_anomaly_detection_pipeline`  
**Arquivo:** `airflow/dags/ke24_pipeline.py`  
**Agenda:** `schedule=None` (execução manual)  
**Concorrência:** `max_active_runs=1`  
**Retentativas automáticas:** `retries=0`

A decisão de não repetir automaticamente a escrita evita que uma falha após publicação parcial gere uma segunda publicação antes da reconciliação.

## 2. Etapas da DAG principal

```mermaid
flowchart TD
    A[Preflight: validar lote] --> B{Aprovação humana}
    B -->|Somente previa| C[Fluxo de leitura e prévia]
    B -->|Publicar lote| D[Fluxo com autorização]
    D --> E[Processed incremental]
    E --> F[Análise de anomalias]
    F --> G[Histórico de alertas]
    G --> H[Fila e contexto Sheets]
    H --> I[Snapshot BigQuery]
    I --> J[Planilha KE24 - Rentabilidade]
```

O preflight conta extrações e registros novos e calcula uma **impressão digital SHA-256 do lote**. A aprovação no Airflow é solicitada por `HITLOperator`, que apresenta duas opções:

- **`Somente previa`**: executa a análise sem liberar gravações externas.
- **`Publicar lote`**: autoriza o orquestrador Python a gravar os destinos previstos para o lote validado.

O operador apresenta por padrão a opção de prévia e possui janela de resposta configurada de **1 hora**. O resultado da decisão determina a ramificação a ser executada.

## 3. Orquestrador interno

O módulo `tools/ke24_full_flow.py` executa as etapas efetivas do sistema:

1. **Preflight / RAW**: valida origem, empresas, grupos e o lote.
2. **Ingestão/processed**: incorpora novas extrações, quando existirem.
3. **Machine Learning**: validação temporal ou análise incorporada à prévia dos alertas.
4. **Alertas**: candidatos, recorrências, histórico protegido.
5. **Fila de revisão**: inclusão de alertas no Google Sheets.
6. **Contexto de investigação**: reconciliação dos registros de contexto.
7. **BigQuery processed**: publicação do snapshot completo, quando autorizada.
8. **Rentabilidade**: sincronização do Google Sheets associada à publicação do BigQuery; resumo de execução.

O código ainda contém rótulos herdados `1/7` a `6/7` e `7/8` a `8/8`. Eles devem ser padronizados em futura melhoria de logs; representam uma evolução recente do escopo, não DAGs distintas.

### Seleção automática do caminho

Quando não existem arquivos novos, o fluxo pode optar pelo caminho **rápido**, dispensando a repetição da ingestão. O preflight continua obrigatório. Com novas extrações, executa o caminho completo.

O lote aprovado é conferido novamente antes da escrita, para evitar publicar arquivos diferentes daqueles avaliados na aprovação.

## 4. Componentes técnicos

| Arquivo | Responsabilidade |
|---|---|
| `airflow/dags/ke24_pipeline.py` | DAG, preflight, HITL e ramificações |
| `airflow/dags/ke24_branch_rules.py` | Interpretação da opção de aprovação |
| `airflow/dags/ke24_task_runner.py` | Execução dos subprocessos Python, timeout e diagnósticos |
| `airflow/dags/ke24_notifications.py` | Registro restrito de falhas |
| `tools/ke24_full_flow.py` | Orquestração serial e validação de cada publicação |
| `src/pipeline/run_ke24_bigquery_processed.py` | Atualização/reconciliação da tabela processed |
| `src/pipeline/run_ke24_profitability_sheet.py` | Sincronização da planilha de rentabilidade |

O repositório mantém ainda `airflow/dags/ke24_synthetic_dag.py`, uma DAG sintética separada. Ela não é o fluxo operacional principal; sua configuração de caminhos deve ser verificada antes de uso no Compose atual.

## 5. Execução com Docker Compose

A infraestrutura está em `airflow/compose.yaml` e `airflow/Dockerfile`:

```powershell
# Na raiz do repositório, com airflow/.env e volumes/segredos já preparados
docker compose --env-file airflow/.env -f airflow/compose.yaml up -d --build

# Verificar estado dos serviços
docker compose --env-file airflow/.env -f airflow/compose.yaml ps

# Consultar logs do serviço
docker compose --env-file airflow/.env -f airflow/compose.yaml logs --tail=150 airflow
```

A UI é exposta somente no endereço local `http://127.0.0.1:8080`. O Airflow depende de um volume de autenticação existente, diretórios locais montados com tokens e snapshot de revisão e credenciais de aplicação Google Cloud.

Consulte [Configuração e execução](configuracao-execucao.md) antes de subir o ambiente.

## 6. Logs, timeouts e recuperação

O executor `ke24_task_runner.py` registra início, duração, código de retorno e, em caso de falha, a última etapa interna identificada. Também pode exibir parte do stdout/stderr para diagnóstico. O callback de falha registra DAG e tarefa sem despejar automaticamente dados completos do contexto.

**Cuidados:**

- Logs detalhados podem conter metadados privados. Restrinja o acesso ao Airflow e aos volumes de logs.
- Se uma tarefa falhar **depois** de gravar no Drive, no Sheets ou no BigQuery, não execute uma nova publicação sem reconciliação.
- O Airflow não torna transações entre Drive, BigQuery e Sheets atomicamente reversíveis.
- A sincronização da planilha `ke24_alerts` do Looker usa comando separado; não é etapa explícita dessa DAG.

## 7. Ponto de revisão técnica da versão 870930f

No `tools/ke24_full_flow.py` do commit analisado, a **prévia do BigQuery está indentada dentro do `else` de `if ctx_new`**, isto é, é executada apenas quando o contexto já está sincronizado (`ctx_new == 0`). Já a publicação BigQuery fica fora dessa condição. Antes de considerar o fluxo de prévia completo em todos os cenários, recomenda-se corrigir a indentação e executar testes para `ctx_new > 0` e `ctx_new == 0`.

Este registro descreve uma **observação de revisão estática do código**; não equivale à comprovação de falha em uma execução específica.
