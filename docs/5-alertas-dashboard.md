# Alertas, revisão humana e dashboards

## 1. Objetivo

Os alertas permitem que profissionais de finanças investiguem ocorrências identificadas pelo modelo. O sistema separa o **histórico técnico de alertas** da **classificação humana**, para impedir que uma nova execução substitua indevidamente o trabalho de revisão.

## 2. Histórico de alertas

Após a detecção e a validação dos candidatos, `src/pipeline/run_ke24_drive_alert_persistence.py` prepara a persistência no Google Drive. O fluxo consulta o histórico existente, verifica recorrências e só publica quando há novos alertas e a operação foi autorizada.

Os identificadores de alerta possuem padrão técnico como `ALT_...`; o histórico é associado a um manifesto de publicação. Em situações ambíguas, o fluxo bloqueia a escrita para evitar inconsistências.

**Referências:** `src/loading/ke24_drive_alert_history.py`, `src/review/ke24_review_recurrence.py`.

## 3. Fila de revisão em Google Sheets

Existe uma planilha privada de revisão operacional, configurada pela variável `KE24_REVIEW_SPREADSHEET_ID`. O módulo `src/review/run_ke24_review_sheet.py` prepara novas linhas a partir do histórico de alertas, sem sobrescrever linhas e classificações existentes.

O fluxo compara os alertas já presentes com os novos, verifica a consistência do snapshot confiável e mantém uma aba de **contexto de investigação**. Há controles para não aceitar silenciosamente pedidos de revisão não autenticados.

**Comandos:**

```bash
# Inspeciona a fila sem modificar alertas
python -m src.review.run_ke24_review_sheet --preview

# Publicação explícita de novas linhas (após validar o estado remoto)
python -m src.review.run_ke24_review_sheet --publish --confirm-publish
```

## 4. Status operacionais

Os estados previstos no fluxo de revisão são:

| Status interno | Significado |
|---|---|
| `PENDING` | Aguarda análise humana |
| `IN_REVIEW` | Em investigação |
| `CONFIRMED_ERROR` | Revisão confirmou a existência de erro financeiro |
| `CORRECTED` | Correção foi confirmada no processo correspondente |
| `NOT_AN_ERROR` | Variação considerada esperada, sem erro identificado |

As transições entre estados são controladas por `src/review/ke24_review_workflow.py`. Por exemplo, uma ocorrência passa de `PENDING` para `IN_REVIEW`, e pode ser confirmada como erro ou marcada como variação esperada. A atualização dos estados não significa que o pipeline corrige lançamentos no ERP.

## 5. Fontes para o Looker Studio

O projeto possui **fontes com finalidades diferentes**. É importante manter essa distinção ao conectar relatórios:

| Fonte | Finalidade | Integração |
|---|---|---|
| Planilha de revisão | Acompanhar alertas e o trabalho humano | `KE24_REVIEW_SPREADSHEET_ID` |
| Planilha de alertas minimizados | Visualização protegida de alertas, com informações reduzidas | `KE24_LOOKER_SPREADSHEET_ID`, aba `ke24_alerts` |
| Planilha de rentabilidade | Indicadores financeiros agregados da KE24 | `KE24_PROFITABILITY_SPREADSHEET_ID`, aba `rentabilidade_ke24` |

A planilha de alertas minimizados é gerenciada por `src/pipeline/run_ke24_drive_looker_sync.py`, que possui prévia e publicação próprias. **Na versão analisada, esse comando não aparece como etapa explícita da DAG principal do Airflow.** Portanto, sua atualização não deve ser presumida a partir do status de sucesso da DAG.

```bash
# Prévia da base de alertas usada como fonte no Looker
python -m src.pipeline.run_ke24_drive_looker_sync

# Publicação explícita da planilha minimizada
python -m src.pipeline.run_ke24_drive_looker_sync --publish
```

## 6. Indicadores sugeridos para os relatórios

As visualizações podem apresentar: alertas por empresa e por competência, distribuição de status, quantidade pendente (`PENDING`), quantidade de erros confirmados (`CONFIRMED_ERROR`), quantidade corrigida (`CORRECTED`) e evolução das análises. O painel de rentabilidade pode incluir receita, vendas líquidas, custos e Margem de Contribuição por competência, empresa e demais dimensões disponíveis.

**Observação:** os indicadores acima são sugestões de apresentação. A disponibilidade exata no painel depende das fontes de dados e campos configurados no Looker Studio; não implica que todos estejam criados ou atualizados automaticamente.

## 7. Verificação após publicar

1. Verificar os totais de alertas do histórico no Drive.
2. Confirmar que a fila de revisão contém os IDs esperados, sem duplicações.
3. Confirmar que o contexto acompanha a quantidade do histórico e da fila.
4. Conferir se as classificações humanas anteriores foram preservadas.
5. Identificar **qual planilha/aba** é a fonte do relatório no Looker Studio.
6. Confirmar atualização da fonte e dos filtros do dashboard.

> **Boas práticas:** compartilhar apenas versões protegidas ou autorizadas das planilhas. Não incluir IDs de planilhas privadas e informações financeiras reais em capturas de tela públicas.
