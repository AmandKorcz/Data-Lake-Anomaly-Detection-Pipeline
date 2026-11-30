# Ingestão e validação de dados KE24

## 1. Origem

A entrada principal são planilhas **XLSX** exportadas da transação **SAP KE24 (CO-PA)** e disponibilizadas em uma pasta `raw` do **Google Drive**. O leitor usa a API do Drive e percorre os arquivos da pasta informada em `KE24_DRIVE_RAW_FOLDER_ID`, desconsiderando arquivos temporários que começam por `~$`.

O projeto não realiza conexão direta ao SAP nesta implementação: trabalha sobre **extrações disponibilizadas no Drive**.

**Arquivos principais:**

- `src/ingestion/google_drive_client.py`: autenticação, listagem e download.
- `src/ingestion/prepare_ke24.py`: interpretação e preparação das extrações.
- `src/pipeline/run_ke24_drive_ingestion.py`: validação e preparação da carga incremental.
- `src/loading/ke24_drive_source_selection.py`: seleção das fontes.
- `src/loading/ke24_drive_manifest.py`: leitura do manifesto.
- `src/loading/plan_ke24_incremental.py`: planejamento de lotes e impressão digital do batch.

## 2. Contrato de qualidade

O pipeline confere o layout da base a partir de `config/ke24_schema.json` e as regras de qualidade de `config/ke24_quality_rules.json`.

Regras explicitamente definidas no JSON:

| Regra | Campos / aplicação |
|---|---|
| Obrigatórios não nulos | `currency`, `period`, `period_year`, `company_code` |
| Valor equivalente a inteiro | `period` |
| Medidas numéricas | A partir da coluna `sales_quantity` |
| Estrutura | Compatibilidade com as colunas esperadas no schema |

A implementação também valida consistência de metadados, campos requeridos e tipos de medidas. Arquivos ou lotes inconsistentes devem ser corrigidos ou analisados antes de publicar.

## 3. Rastreabilidade

Os registros incluem metadados técnicos que permitem identificar o carregamento e a origem:

| Coluna | Finalidade |
|---|---|
| `_load_id` | Identificar uma execução/carga |
| `_source_file_sha256` | Identificar o conteúdo de origem, com proteção posterior prevista na política |
| `_source_system` | Identificar o sistema de origem |
| `_source_file` | Identificar o arquivo de origem, sujeito à tokenização |
| `_source_row_number` | Identificar a linha no arquivo |
| `_ingested_at_utc` | Registrar a data/hora de ingestão em UTC |

Esses campos apoiam auditoria e detecção de duplicidade; não devem ser removidos indiscriminadamente.

## 4. Proteção de dados

A política em `config/ke24_privacy_policy.json` (versão `0.2`, status `APPROVED` no código consultado) define quais dimensões permanecem legíveis e quais são tokenizadas. Exemplos de identificadores protegidos: `company_code`, `plant`, `profit_center`, `customer`, `product` e `reference_document`.

A tokenização dos identificadores usa o padrão `TKN_` seguido de caracteres hexadecimais. A configuração é aplicada por `src/privacy/` e depende de uma **chave HMAC privada**, que jamais deve ser versionada.

> A tokenização protege identificadores, mas não significa que toda medida financeira seja removida. A política atual mantém medidas, de modo que permissões e compartilhamento continuam sendo parte essencial da segurança.

## 5. Controle incremental

O manifesto da camada processed é consultado **antes do download completo de arquivos já conhecidos**. O fluxo identifica as extrações novas, confere o conjunto de registros e calcula uma **impressão digital do lote**, usada para detectar mudanças entre a prévia e a publicação.

A prévia informa quantos arquivos são novos e quantos registros serão incorporados. A publicação incremental utiliza `--publish-incremental` e, no fluxo aprovado pelo Airflow, `--expected-batch` para validar o lote autorizado.

Comandos de referência, executados na raiz do repositório com o ambiente configurado:

```bash
# Prévia de ingestão (sem publicação)
python -m src.pipeline.run_ke24_drive_ingestion

# Preflight com impressão digital do lote
python -m tools.ke24_new_company_preflight --batch-fingerprint
```

**Não execute a publicação isolada sem conferir o manifesto e o estado remoto.** Para o fluxo completo, prefira a orquestração, que incorpora as validações e aprovações.

## 6. Casos que bloqueiam o processamento

- Extração com layout divergente ou campos obrigatórios ausentes.
- Registro sem metadados essenciais ou medidas incompatíveis com o contrato.
- Arquivo/lote que conflita com o manifesto ou mudou entre prévia e aprovação.
- Política de privacidade, tokenização ou configuração obrigatória inválida.
- Empresa sem alias privado configurado para a apresentação de rentabilidade.
- Grupo empresa/moeda sem quantidade mínima de registros adequada às validações do modelo, conforme o preflight.

## 7. Critérios para considerar a ingestão correta

- O preflight conclui com `Preflight E2E: APROVADO`.
- As quantidades de arquivos e registros novos são coerentes.
- A camada processed é validada após publicar.
- Uma segunda prévia indica ausência de arquivos novos para o mesmo lote.
- Nenhum dado sensível bruto ou segredo foi incluído no commit, log público ou planilha compartilhada.
