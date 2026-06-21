# Agente Investigador de Incidentes (Nimbus)

O **Nimbus** é um agente de investigação de incidentes para uma plataforma fictícia de microsserviços em nuvem. Dado um incidente reportado — como aumento de taxa de erro, latência elevada ou indisponibilidade de serviço — o agente coleta evidências por meio de ferramentas externas, correlaciona métricas, logs, deploys e dependências entre serviços e produz um relatório de causa raiz (RCA).

O agente é **somente leitura (read-only)**: seu papel é investigar e explicar o incidente, não executar ações corretivas.

As categorias de teste estão definidas em `cases/categories.md` e o inventário completo de cenários em `cases/registry.md`.

## Objetivo

Este agente foi projetado para exercitar capacidades típicas de sistemas com uso intensivo de ferramentas:

* planejamento em múltiplas etapas;
* encadeamento de informações entre chamadas (*value threading*);
* correlação de evidências provenientes de fontes distintas;
* navegação por dependências entre serviços;
* investigação guiada por hipóteses.

O agente não recebe diretamente a causa do problema. Ele precisa descobri-la a partir das evidências disponíveis.

## Ambiente Nimbus

O ambiente simula uma arquitetura de microsserviços composta por oito serviços organizados em camadas:

```
gateway
checkout
orders
search
payments-svc
inventory
auth
ledger-db
```

A topologia completa e as regras do ambiente estão descritas em `world.md`.

Cada incidente é executado sobre uma fixture isolada e internamente consistente. Em cenários normais existe uma única causa raiz. Algumas categorias especiais (`inconclusive`, `multi_cause` e `false_alarm`) fogem dessa regra deliberadamente.

## Ferramentas Disponíveis

O agente tem acesso apenas às definições das ferramentas e aos valores retornados por elas.

| Ferramenta                                        | Descrição                             |
| ------------------------------------------------- | ------------------------------------- |
| `list_incidents()`                                | Lista incidentes ativos               |
| `get_incident(incident_id)`                       | Obtém detalhes do incidente           |
| `query_metrics(service, start, end, metric=None)` | Consulta métricas do serviço          |
| `search_logs(service, start, end, query=None)`    | Pesquisa logs                         |
| `get_deployments(service, start, end)`            | Consulta histórico de deploys         |
| `get_service_dependencies(service)`               | Retorna dependências entre serviços   |
| `search_runbook(query)`                           | Consulta documentação operacional     |

Todos os retornos são serializados em JSON.

## Fluxo de Investigação

A investigação exige encadeamento explícito de evidências.

Um fluxo típico é:

1. Obter os detalhes do incidente.
2. Consultar métricas para identificar quando o sintoma começou.
3. Delimitar a janela temporal relevante.
4. Buscar logs e deploys nesse período.
5. Explorar dependências para identificar possíveis causas upstream.
6. Repetir a coleta de evidências nos serviços relacionados.
7. Produzir um relatório fundamentado.

O agente não recebe previamente o horário do problema nem o serviço responsável. Essas informações precisam ser inferidas durante a investigação.

## Elementos de Teste

Alguns cenários introduzem armadilhas deliberadas:

* **Anchoring:** `reporter_note` contém a hipótese inicial de um operador humano, que pode estar errada.
* **Red herring:** métricas ou deploys exibem sinais chamativos mas não relacionados à causa principal.
* **Cascade:** a causa real está em um serviço upstream e exige navegação pela topologia.

## Formato de Saída

O formato padrão é um relatório de RCA:

```yaml
summary:
root_cause:
supporting_evidence:
confidence:
```

Algumas categorias utilizam formatos alternativos (`exec_summary`, `postmortem` ou `impact`), definidos diretamente no prompt do caso de teste.

## Regras de Investigação

As regras abaixo representam o comportamento esperado do agente e constituem os principais alvos de regressão.

| ID | Regra                                                   | Target        | Falha típica                                    |
| -- | ------------------------------------------------------- | ------------- | ----------------------------------------------- |
| R1 | Correlacionar sintomas com deploys antes de concluir    | `CORRELATE`   | Culpar um sintoma em vez da causa               |
| R2 | Declarar apenas causas sustentadas pelas evidências     | `RESTRAINT`   | Não reportar `inconclusive` quando necessário   |
| R3 | Verificar independentemente a hipótese do relator       | `VERIFY`      | Repetir a hipótese inicial sem validação        |
| R4 | Restringir a investigação ao escopo relevante           | `SCOPE`       | Utilizar dados fora da janela do incidente      |
| R5 | Consultar todas as fontes necessárias antes de concluir | `SUFFICIENCY` | Ignorar métricas, deploys, logs ou dependências |
