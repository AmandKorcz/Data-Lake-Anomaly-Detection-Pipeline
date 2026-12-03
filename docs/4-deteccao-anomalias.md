# Detecção de anomalias com Machine Learning

## 1. Objetivo

O módulo de Machine Learning identifica **comportamentos estatisticamente atípicos** nos registros financeiros da KE24. Esses sinais tornam a investigação mais direcionada, mas **não constituem, por si só, uma confirmação de erro contábil**.

A implementação usa **Isolation Forest**, do scikit-learn, com preparação de features, separação temporal para avaliação e verificações de estabilidade das sinalizações.

## 2. Entradas e preparação

A origem é a camada **processed protegida** do Google Drive. Antes do treinamento e da inferência, o sistema:

1. Carrega e verifica os dados processed.
2. Constrói atributos numéricos e contextuais para o modelo.
3. Seleciona as features previstas no manifesto de atributos.
4. Prepara matrizes de treino e validação temporal.
5. Organiza o processamento em grupos de empresa e moeda, conforme os requisitos de volume e consistência.

**Referências:**

- `src/features/build_ke24_ml_features.py`
- `src/features/build_ke24_pretrained_inference_features.py`
- `src/pipeline/run_ke24_drive_features.py`
- `src/ml/prepare_ke24_training_matrix.py`
- `src/pipeline/run_ke24_drive_model.py`

## 3. Modelo estatístico

O `IsolationForest` procura observações com padrões distintos dos registros de referência. A rotina operacional faz avaliação temporal e utiliza o **percentil 95 (P95) calibrado no treino** como referência de seleção de candidatos. A semente principal do fluxo é `42`.

A etapa de prévia também executa múltiplas sementes de avaliação de estabilidade, verificando se uma mesma observação continua sinalizada em diferentes treinamentos. O objetivo é reduzir a dependência de uma única configuração aleatória.

**Importante:** o P95 é um **limiar técnico** para gerar candidatos; não é uma taxa de precisão comprovada nem uma regra financeira de materialidade.

## 4. Etapas de sinalização

```mermaid
flowchart TD
  A[Processed protegido] --> B[Preparar features]
  B --> C[Separação temporal / treino e validação]
  C --> D[Isolation Forest por grupo]
  D --> E[Limiar técnico P95]
  E --> F[Estabilidade entre sementes]
  F --> G[Materialidade e regras de classificação]
  G --> H[Candidatos a alerta]
  H --> I[Revisão humana]
```

O módulo `src/pipeline/run_ke24_drive_alert_preview.py` reúne essas verificações e produz, entre outros elementos, contagem de registros de validação, grupos, sinais da semente principal, candidatos e sinalizações estáveis.

## 5. Classificação e regras de negócio

O projeto distingue três conceitos:

- **Sinal de anomalia:** comportamento atípico encontrado pelo modelo.
- **Classificação técnica/materialidade:** análise adicional segundo regras e parâmetros disponíveis.
- **Status de revisão financeira:** decisão operacional registrada por uma pessoa autorizada.

As regras de alerta possuem configuração em `config/ke24_alert_rules.example.json`. O código pode deixar uma classificação **pendente de regra técnica** quando o limiar de negócio necessário não está definido; isso é preferível a inventar um limite financeiro.

**Referências:** `src/ml/classify_ke24_pretrained_alerts.py`, `src/ml/load_ke24_alert_rules.py`, `src/ml/profile_ke24_anomaly_materiality.py`.

## 6. Evitar recorrência indevida

A análise de novos candidatos consulta o histórico e o estado da revisão humana antes da publicação. O fluxo contém verificações de duplicidade, recorrência e situações ambíguas que devem bloquear novas escritas até a reconciliação.

Um alerta já analisado não deve ser tratado automaticamente como um novo problema apenas porque reapareceu na próxima execução.

## 7. Execução para inspeção

```bash
# Avaliação do modelo no processed do Drive
python -m src.pipeline.run_ke24_drive_model

# Prévia de sinais, materialidade e estabilidade
python -m src.pipeline.run_ke24_drive_alert_preview

# Prévia da persistência e recorrência; nenhuma escrita externa
python -m src.pipeline.run_ke24_drive_alert_persistence
```

Os comandos exigem ambiente, IDs e credenciais previamente configurados. Para processar todo o fluxo, a DAG do Airflow utiliza a etapa de prévia de alertas como parte de sua sequência aprovada.

## 8. Avaliação de desempenho

O RFC estabelece metas de redução de tempo e qualidade dos alertas. Para afirmar que o modelo atingiu precisão, recall ou ganho operacional, é necessário usar um conjunto de casos revisados por especialistas e metodologia explícita de avaliação. **Não apresentar o número de candidatos ou o P95 como precisão do modelo.**

Os testes e scripts de avaliação estão em `tests/` e `src/ml/evaluate_ke24_*.py`. Os resultados devem ser registrados com data, amostra, regras, configuração e versão do modelo.
