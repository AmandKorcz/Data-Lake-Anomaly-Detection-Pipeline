# Execução local do pipeline KE24 para avaliação

Este guia descreve como executar o pipeline a partir de arquivos Excel locais. O fluxo começa em `data/raw`, valida e processa os dados, treina o Isolation Forest com períodos anteriores do próprio lote e detecta anomalias no período mais recente de cada grupo empresa/moeda.

Para permitir que os professores avaliadores reproduzam o fluxo usando os arquivos Excel de entrada, sem depender de credenciais ou acesso aos recursos privados da conta Google, esta execução processa os dados localmente. Ela não consulta Google Drive, BigQuery, Google Sheets, fila de revisão nem histórico de alertas; os resultados são gravados no próprio projeto.

## 1. Clonar o repositório

Abra o PowerShell e clone o repositório:

```powershell
git clone https://github.com/AmandKorcz/Data-Lake-Anomaly-Detection-Pipeline.git
cd Data-Lake-Anomaly-Detection-Pipeline
```


## 2. Preparar o Python e as dependências

Confira a instalação do Python:

```powershell
python --version
```

Crie e ative um ambiente virtual dentro da pasta do repositório:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Instale somente as dependências da execução local:

```powershell
python -m pip install -r requirements_local.txt
```

O arquivo local inclui bibliotecas para ler Excel, processar dados, gravar Parquet e executar o Isolation Forest. Para este roteiro não é necessário configurar OAuth, tokens Google, conta GCP ou Docker.

Para confirmar que o ambiente virtual está ativo:

```powershell
python -c "import sys; print(sys.executable)"
```

O caminho retornado deve apontar para `.venv` dentro do repositório.

## 3. Disponibilizar os arquivos Excel

Você pode encontrar exemplos anonimizados da organização na pasta a seguir:

```text
https://drive.google.com/drive/u/0/folders/13c_8_temQrktKg5ct2v3LpKMUCVevAwY
```

Copie um ou mais arquivos KE24 `.xlsx` para:

```text
data/raw/
```

Confira se o PowerShell encontra os arquivos:

```powershell
Get-ChildItem .\data\raw\*.xlsx
```

Os arquivos precisam seguir o contrato KE24 do projeto: conter as colunas esperadas, incluindo `sales_quantity`, `period` e `period_year`. Quando forem usados vários arquivos, eles devem ter o mesmo layout e a mesma ordem de colunas. Arquivos temporários do Excel com prefixo `~$` são ignorados.

O `.gitignore` exclui o conteúdo de `data/raw`. Portanto, o Excel precisa ser disponibilizado separadamente para quem for repetir a avaliação; ele não é baixado junto com o clone do repositório.

## 4. Executar o pipeline

Na raiz do repositório e com `.venv` ativo, execute:

```powershell
python -m src.pipeline.run_ke24_local
```

Na primeira execução, o runner cria automaticamente uma chave HMAC local em:

```text
runtime/secrets/ke24_hmac_dev.key
```

Essa chave é usada para pseudonimizar identificadores e fica na pasta `runtime`, ignorada pelo Git. Mantenha-a entre execuções se precisar preservar os mesmos tokens. Não envie a chave ao repositório.

## 5. Acompanhar as etapas no terminal

O runner separa a execução com linhas de hífens e identifica seis etapas:

1. **Ingestão local e pseudonimização:** lê os Excel em `data/raw`, gera metadados de rastreabilidade, remove linhas de totais finais e pseudonimiza identificadores.
2. **Validação de qualidade:** valida o schema KE24, os metadados técnicos, os campos obrigatórios e as medidas financeiras.
3. **Geração da camada processed:** converte medidas para tipos numéricos, cria campos temporais e grava o Parquet processado.
4. **Engenharia de atributos:** prepara medidas e atributos derivados. A seleção das medidas ativas considera apenas os registros de treino.
5. **Treinamento temporal:** treina um Isolation Forest para cada grupo empresa/moeda usando os períodos anteriores do lote.
6. **Detecção e exportação:** aplica o modelo ao período mais recente reservado e grava um CSV local com os scores e indicadores.

Para cada grupo empresa/moeda, o modelo exige pelo menos 20 registros de treino e ao menos um registro no período reservado. A separação temporal é feita com as datas existentes nos Excel. Na versão local não há leitura de histórico de execuções anteriores.

## 6. Conferir os arquivos gerados

Após a execução, os principais arquivos são:

| Caminho | Conteúdo |
|---|---|
| `data/staging/ke24_staging.parquet` | Extrações consolidadas e pseudonimizadas |
| `data/staging/ke24_column_mapping.csv` | Mapeamento entre colunas de origem e nomes técnicos |
| `data/processed/ke24_processed.parquet` | Dados validados e transformados |
| `data/curated/ke24_local_anomaly_results.csv` | Scores e sinalizações do período reservado |

Valide a existência dos três artefatos principais:

```powershell
Test-Path .\data\staging\ke24_staging.parquet
Test-Path .\data\processed\ke24_processed.parquet
Test-Path .\data\curated\ke24_local_anomaly_results.csv
```

Todos devem retornar `True`. Para inspecionar as primeiras linhas do resultado:

```powershell
Import-Csv .\data\curated\ke24_local_anomaly_results.csv |
    Select-Object -First 5
```

O CSV contém somente registros do período reservado para detecção, com identificadores pseudonimizados. Os dados intermediários e resultados locais também são ignorados pelo Git.

## 7. Interpretar as contagens

O resumo final mostra, entre outros valores:

- registros de treino;
- registros analisados no período reservado;
- **anomalias sinalizadas pelo Isolation Forest**;
- registros com score igual ou superior ao percentil 95 calculado no treino;
- localização do CSV detalhado.

A contagem automática do Isolation Forest é o resultado principal para informar quantas anomalias foram sinalizadas pelo modelo. A contagem do percentil 95 é uma referência auxiliar; são critérios diferentes e não devem ser somados.

Como o teste não utiliza rótulos confirmados para cada registro, as sinalizações não medem precisão ou recall e não confirmam fraude. Elas indicam registros que o modelo considera atípicos em relação aos dados de treino disponíveis.

As contagens podem diferir de uma execução anterior que treinava e pontuava o mesmo lote. Nesta execução, o modelo é treinado com períodos anteriores e pontua apenas o período mais recente reservado.

## 8. Diagnóstico rápido

| Mensagem ou problema | O que conferir |
|---|---|
| Nenhum `.xlsx` encontrado | Confirme que os arquivos estão diretamente em `data/raw` e têm extensão `.xlsx`. |
| Schema reprovado | Confira os nomes, a quantidade e a ordem das colunas em relação ao contrato KE24. |
| Medida ou período inválido | Confira valores de `sales_quantity`, `period` e `period_year` no Excel. |
| Menos de 20 registros de treino | Confirme que o lote contém períodos anteriores suficientes em cada grupo empresa/moeda. |
| Nenhum período para validar | Confirme que cada grupo empresa/moeda possui dados em mais de um período. |
| `ModuleNotFoundError` | Ative `.venv` e execute novamente `python -m pip install -r requirements_local.txt`. |
| Arquivo de saída bloqueado | Feche o Parquet ou CSV em outro programa e rode novamente. |
