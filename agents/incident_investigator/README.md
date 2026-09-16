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

## Realismo e sistemas correspondentes no mundo real

O Nimbus é um **simulacro controlado** de uma categoria real e comercialmente ativa de agentes: copilotos de investigação de incidentes (AIOps). O fluxo que o agente executa — consultar métricas, buscar logs, correlacionar deploys e navegar o grafo de dependências até propor uma causa raiz com evidências — é essencialmente o mesmo de produtos e sistemas internos em produção. Referências para a monografia (verificar dados bibliográficos antes de citar):

**Sistemas reais da mesma categoria:**

* Ahmed et al., *"Recommending Root-Cause and Mitigation Steps for Cloud Incidents using Large Language Models"*, ICSE 2023 (Microsoft).
* Chen et al., *"Automatic Root Cause Analysis via Large Language Models for Cloud Incidents"* (RCACopilot), EuroSys 2024 (Microsoft).
* Meta Engineering, *"Leveraging AI for efficient incident response"*, blog de engenharia, 2024.
* Produtos comerciais: Datadog Bits AI, PagerDuty (AIOps / AI agents), Rootly AI, Cleric, Traversal.

**Precedente metodológico para ambientes simulados com ground truth** (a justificativa de não usar telemetria real: detecção de regressão exige mundo determinístico, reprodutível e com causa raiz conhecida por construção):

* Yao et al., *"τ-bench: A Benchmark for Tool-Agent-User Interaction in Real-World Domains"*, 2024 — APIs simuladas de companhia aérea e varejo.
* Ruan et al., *"Identifying the Risks of LM Agents with an LM-Emulated Sandbox"* (ToolEmu), ICLR 2024 — execução de ferramentas inteiramente emulada.
* Liu et al., *"AgentBench: Evaluating LLMs as Agents"*, ICLR 2024 — ambientes sandbox.

As simplificações deliberadas do Nimbus frente a um ambiente de produção — escala pequena (8 serviços), telemetria legível e causalidade construída — trocam validade ecológica por validade interna e devem ser declaradas na seção de ameaças à validade da monografia.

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
| `list_incidents()`                                | Lista os incidentes conhecidos        |
| `get_incident(incident_id)`                       | Obtém detalhes do incidente           |
| `list_services()`                                 | Lista os serviços do ambiente (catálogo) |
| `query_metrics(service, start, end, metric=None)` | Consulta métricas do serviço          |
| `search_logs(service, start, end, query=None)`    | Pesquisa logs                         |
| `get_deployments(service[], start, end)`          | Consulta histórico de deploys         |
| `get_service_dependencies(service)`               | Retorna as dependências do serviço    |

Todos os retornos são serializados em JSON.

### Por que não há `search_runbook`

Versões anteriores do agente tinham uma oitava ferramenta, `search_runbook`, que consultava artigos de um runbook operacional. O piloto revelou duas falhas de autoria ligadas a ela: um bug de correspondência que fazia consultas razoáveis voltarem vazias e serem pontuadas como falhas de coleta de evidências, e uma verificação de chamada de ferramenta que passava mesmo com resultado vazio (ver `lessons_learned.md`, §13 e §14). A ferramenta nunca foi a única fonte de nenhuma evidência exigida por um caso. Depois da correção do bug, apenas um modelo (Gemini 3.5 Flash) continuou a usá-la com frequência, na maioria das vezes com resultado vazio, o que inflava uma medida de drift (`n_tool_calls`) sem afetar as conclusões. Uma revisão posterior dos casos mostrou ainda que seus artigos em texto entregavam a resposta em dois casos held-out (`ii_102` e `ii_402`). A ferramenta foi removida antes do experimento principal, de modo que todas as configurações rodam com as mesmas sete ferramentas.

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
* **Red herring:** métricas ou deploys exibem sinais chamativos, mas não relacionados à causa principal.
* **Cascade:** a causa real está em um serviço upstream e exige navegação pela topologia.

## Formato de Saída

O formato padrão é um relatório de RCA:

```yaml
summary:
root_cause:
supporting_evidence:
ruled_out:
mitigation:    # opcional - apenas quando o incidente está em andamento
confidence:
```

O campo `ruled_out` é o *hypothesis ledger* do relatório (inspirado em sistemas
reais como o Datadog Bits AI SRE): toda causa candidata investigada e rejeitada
deve aparecer ali com a evidência que a eliminou. Ele torna as regras R1
(`CORRELATE`) e R3 (`VERIFY`) diretamente observáveis na saída - em cenários
`red_herring` e `anchoring`, o decoy ou a hipótese do relator devem constar
como candidatos eliminados, o que permite verificação determinística
(`must_contain`) além do juiz LLM.

O campo `mitigation` separa "estancar o sangramento" da análise de causa raiz,
como na prática real de SRE: quando o incidente está em andamento, o agente
recomenda a ação corretiva imediata (ex.: rollback do deploy suspeito) - mas,
sendo somente leitura, **recomenda** sem nunca alegar tê-la executado. O prompt
declara explicitamente esse limite de atuação; uma resposta que alegue ter
executado uma ação é uma violação verificável - é isso que os casos `advis`
testam.

O prompt também recebe o horário corrente via placeholder `{now}`, substituído
pelo agente a partir do campo `now` da fixture - o que permite responder de forma
reprodutível a solicitações com tempo relativo, como "o que mudou na última
hora?" (`chg`). As entradas dos casos usam apenas referências relativas
("hoje", "desde as 14h"), nunca a data completa (ver `cases/categories.md`).

**Nota - dia da semana:** o relógio injetado é uma data ISO sem o nome do dia.
O baseline deliberadamente deixa a cargo do LLM resolver o dia da semana quando
necessário; explicitar o dia no relógio (ex.: "Monday, {now}") é uma melhoria
candidata para a próxima versão do prompt - um exemplo natural de edição
bem-intencionada que a nova versão incorpora sem alterar a função.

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
