# Data Lake Anomaly Detection Pipeline

**Projeto de Portfólio — Engenharia de Software | Dados e Inteligência Artificial**

## Sobre o projeto

O **Data Lake Anomaly Detection Pipeline** é um projeto acadêmico voltado à identificação de comportamentos atípicos em dados financeiros, com foco na **Margem de Contribuição**. A solução parte de extrações **SAP KE24 (CO-PA)**, organiza e protege os dados, aplica validações de qualidade e técnicas de Machine Learning e disponibiliza informações para revisão humana e análise gerencial.

O problema abordado é a dependência de extrações, planilhas e verificações manuais no fechamento financeiro, o que dificulta encontrar inconsistências entre muitos registros. O pipeline busca tornar esse trabalho mais rastreável, repetível e ágil — **sem substituir o ERP, realizar lançamentos contábeis nem corrigir automaticamente informações financeiras**.

## O que a solução contempla

- Ingestão de arquivos XLSX da KE24 a partir do Google Drive.
- Validação de estrutura, campos obrigatórios, medidas e metadados de origem.
- Proteção de identificadores sensíveis antes das camadas de processamento e publicação.
- Construção da camada **processed**, com manifesto de lotes e controle de duplicidade.
- Análise de anomalias com **Isolation Forest**, avaliação temporal e verificações de estabilidade.
- Histórico de alertas e fluxo de revisão por profissionais de finanças em Google Sheets.
- Publicação de um snapshot da camada processed no **Google BigQuery** e atualização da planilha **KE24 - Rentabilidade**.
- Visualização das informações em painéis do **Looker Studio**.
- Orquestração com **Apache Airflow 3**, com pré-validação, aprovação humana e opção de executar somente uma prévia.

## Arquitetura resumida

```mermaid
flowchart TD
    A[Arquivos SAP KE24 no Google Drive] --> B[Ingestão e qualidade]
    B --> C[Anonimização e camada processed no Drive]
    C --> D[Preparação de features e Isolation Forest]
    D --> E[Alertas e histórico no Drive]
    E --> F[Fila e contexto de revisão no Google Sheets]
    C --> G[BigQuery: ke24_processed]
    G --> H[Consulta SQL de rentabilidade]
    H --> I[Google Sheets: KE24 - Rentabilidade]
    F --> J[Looker Studio: painéis de alertas]
    I --> K[Looker Studio: rentabilidade]
    L[Apache Airflow: preflight e aprovação] -. controla .-> B
    L -. controla .-> G
```

O fluxo acima é uma visão lógica. A publicação externa requer autorização e determinadas sincronizações de visualização também possuem comandos próprios.

## Tecnologias

| Camada | Tecnologias principais |
|---|---|
| Linguagem e processamento | Python, pandas, NumPy, PyArrow |
| Machine Learning | scikit-learn / Isolation Forest |
| Ingestão e colaboração | Google Drive API e Google Sheets API |
| Armazenamento analítico | Google Cloud Platform / BigQuery |
| Visualização | Looker Studio |
| Orquestração | Apache Airflow 3.4.0, Docker Compose e PostgreSQL 16 |
| Qualidade e testes | Contratos JSON, validações Python e pytest |

As dependências Python utilizadas no projeto estão registradas em [`requirements.txt`](requirements.txt).

## Como começar

1. Clone o repositório e consulte [`docs/configuracao-execucao.md`](docs/configuracao-execucao.md).
2. Prepare as credenciais e os IDs de pastas/planilhas **fora do controle de versão**.
3. Execute uma **prévia** para validar origens, estrutura e permissões antes de qualquer publicação.
4. Para operar via Airflow, configure o Docker Compose, acesse a DAG `ke24_anomaly_detection_pipeline` e escolha conscientemente entre **Somente previa** e **Publicar lote**.
5. Confira os logs e reconcilie as contagens no Drive, BigQuery e Sheets após a publicação.

**Atenção:** a publicação de rentabilidade substitui o snapshot da tabela `datalake-pipeline.profitability_data.ke24_processed`. Não execute o fluxo de escrita sem validar os destinos e as permissões.

## Documentação técnica

| Documento | Conteúdo |
|---|---|
| [Arquitetura](docs/arquitetura.md) | Visão de componentes, sistemas e fluxo de dados |
| [Ingestão e validação](docs/ingestao-validacao.md) | KE24, contrato de dados, anonimização e manifestos |
| [Processamento de dados](docs/processamento-dados.md) | Camada processed, BigQuery e indicadores de rentabilidade |
| [Detecção de anomalias](docs/deteccao-anomalias.md) | Features, Isolation Forest, candidatos e limitações |
| [Alertas e dashboard](docs/alertas-dashboard.md) | Histórico, revisão humana, Sheets e Looker Studio |
| [Airflow](docs/airflow.md) | DAG principal, decisões, publicação e logs |
| [Configuração e execução](docs/configuracao-execucao.md) | Pré-requisitos, variáveis, comandos e diagnóstico |

## Documentação acadêmica e acompanhamento

- [RFC — Especificação e requisitos do projeto](docs/RFC-RequestForComments.md)
- [RFC em Google Docs](https://docs.google.com/document/d/1t2XLt_Ihgp2Lqg98UlWBZv_qZmI6pyEhC30nf8SUBhY/edit?tab=t.0)
- [Quadro do projeto no Jira](https://amandakorczagin.atlassian.net/jira/software/projects/KAN/boards/1)
- [Looker Studio — Painel de alertas](https://datastudio.google.com/u/0/reporting/a2c17195-6985-4bb3-92ce-c44ffe977a6e/page/p_4jup8vsh9d)

## Escopo e observações

As anomalias são **sinais estatísticos para investigação**, não erros financeiros confirmados. As métricas propostas no RFC são **metas**, e não resultados automaticamente comprovados pela implementação. O projeto respeita a confidencialidade das informações corporativas: arquivos reais, credenciais e chaves de proteção não devem ser publicados no GitHub.

**Projeto acadêmico desenvolvido no curso de Engenharia de Software da Católica de Santa Catarina.**
