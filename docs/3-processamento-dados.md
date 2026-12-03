# Processamento de dados e rentabilidade

## 1. Da extração à camada processed

Após a leitura e validação das extrações KE24, o projeto transforma os registros em uma camada **processed**. O módulo `src/processing/prepare_ke24_processed.py` prepara os campos, normaliza medidas, gera a competência (`period_key`) e valida a estrutura final. A publicação no Google Drive utiliza arquivos **Parquet** e um manifesto dos lotes processados.

O processed é a base compartilhada pelas etapas de Machine Learning e de publicação analítica. A ingestão pode ser incremental, evitando reprocessamento desnecessário de fontes já registradas.

**Código de referência:**

- `src/processing/prepare_ke24_processed.py`
- `src/pipeline/run_ke24_drive_ingestion.py`
- `src/pipeline/run_ke24_drive_features.py`

## 2. Publicação no BigQuery

O pipeline mais recente publica um **snapshot completo** da camada processed na tabela:

```text
datalake-pipeline.profitability_data.ke24_processed
```

O módulo `src/pipeline/run_ke24_bigquery_processed.py`:

1. Carrega do Drive o processed já verificado.
2. Exige registros não vazios e dimensões mínimas completas.
3. Compara quantidades por `company_code`, `period_key` e `currency`.
4. Em modo de publicação, envia o arquivo Parquet para o BigQuery com `WRITE_TRUNCATE` (substitui o conteúdo da tabela).
5. Após a gravação, consulta o BigQuery novamente e compara as contagens com a origem.
6. Opcionalmente sincroniza a planilha de rentabilidade ao usar `--sync-profitability`.

**Importante:** trata-se de uma **substituição de snapshot**, não de um `INSERT` incremental no BigQuery. O incremento é gerenciado antes, nos lotes processed do Drive.

```bash
# Prévia das contagens, sem publicar
python -m src.pipeline.run_ke24_bigquery_processed

# Escrita explícita + sincronização de rentabilidade
# Executar somente após conferir o destino e autorizar a publicação.
python -m src.pipeline.run_ke24_bigquery_processed --publish --sync-profitability
```

A rotina antiga `src/loading/load_ke24_bigquery.py` contém configurações e prévias da tabela `KE24_staging`, mas sua função de gravação está explicitamente **desabilitada**. Portanto, não deve ser apresentada como o mecanismo atual de escrita de ponta a ponta.

## 3. Cálculo de rentabilidade

A consulta SQL está em `sql/ke24_rentabilidade_previa.sql`. Ela agrega os registros processed em dimensões como:

- Empresa, competência, tipo de moeda e moeda.
- Período, ano-calendário, planta e centro de lucro.
- Tipo de evento CO-PA.

Entre os indicadores produzidos estão receita, vendas brutas, impostos, descontos, vendas líquidas, custos de materiais, mão de obra, custos variáveis, **margem de contribuição**, lucro bruto e despesas operacionais.

**Atenção à regra financeira:** o SQL usa os sinais contábeis definidos no mapeamento do projeto. A **fórmula efetivamente implementada** para margem de contribuição soma `direct_labor`, `net_sales`, `material_cost`, `sales_variable_cost`, `variable_overhead` e `scrap_obsolescence`, com os sinais de cada medida preparados nas etapas anteriores da consulta. Não substitua a expressão SQL por uma fórmula simplificada sem validar os sinais e o layout SAP.

O cabeçalho do SQL também informa **indicadores ainda omitidos por dependerem da confirmação de campos técnicos**. Esses itens não devem ser descritos como finalizados.

## 4. Planilha KE24 - Rentabilidade

A sincronização para Google Sheets é realizada por `src/pipeline/run_ke24_profitability_sheet.py`:

- Nome do arquivo: **`KE24 - Rentabilidade`**.
- Nome da aba: **`rentabilidade_ke24`**.
- ID configurado em: `KE24_PROFITABILITY_SPREADSHEET_ID`.
- Origem: consulta SQL no BigQuery.
- Publicação: cria uma matriz validada, escreve os valores e relê para conferir o resultado.

A coluna de empresa apresentada ao usuário usa **alias legível** obtido do cadastro privado `company_aliases.json`; a origem permanece tokenizada. Planta e centro de lucro continuam protegidos.

```bash
# Somente consulta e conferência (não altera a planilha)
python -m src.pipeline.run_ke24_profitability_sheet

# Sincroniza a planilha existente com o resultado do BigQuery
python -m src.pipeline.run_ke24_profitability_sheet --publish
```

A sincronização pode fazer parte da publicação via Airflow quando o fluxo aprovado executa `--publish --sync-profitability`.

## 5. Reconciliação recomendada

Após cada publicação, conferir:

1. Total de registros na camada processed do Drive.
2. Total da tabela `ke24_processed` no BigQuery.
3. Contagens por empresa, competência e moeda.
4. Resultado agregado do SQL de rentabilidade.
5. Quantidade de linhas e data da atualização da aba `rentabilidade_ke24`.
6. Atualização da fonte usada pelo dashboard do Looker Studio.

A conclusão da tarefa no Airflow não substitui a validação das fontes visuais: uma planilha ou gráfico pode estar apontando para outra aba ou fonte de dados.

## 6. Cuidados

- Não publicar dados brutos na tabela ou planilhas acessíveis externamente.
- Não repetir uma publicação após erro de confirmação sem verificar se a gravação remota ocorreu.
- Não misturar medidas de moedas diferentes em indicadores consolidados sem conversão/regra financeira aprovada.
- Tratar a consulta de rentabilidade como **regra implementada sujeita à validação contábil**, não como substituta da apuração oficial do ERP.
