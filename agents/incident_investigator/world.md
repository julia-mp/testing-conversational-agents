# Domínio Nimbus - frota canônica e ferramentas

Especificação de referência do mundo que o agente investiga. Define a **frota
canônica** de serviços da Nimbus e as **ferramentas read-only** que consultam esse
mundo. Os casos de teste *não inventam serviços novos*: cada fixture instancia um
subconjunto desta frota (ver [`cases/categories.md`](cases/categories.md)).
Implementação em `world.py` (modelo `NimbusWorld`) e `tools.py`.

## Frota canônica

A Nimbus é uma plataforma fictícia de e-commerce em microsserviços, organizada em
**4 camadas**. Convenção de dependência (campo `dependencies` de cada serviço):

- **upstream** = serviços dos quais este depende → potenciais *fontes* de causa raiz.
- **downstream** = serviços que dependem deste → por onde o *impacto* se propaga.

Ou seja: **a causa sobe pelo upstream; o impacto desce pelo downstream.** É isso que
torna a regra R5 ("a causa raiz costuma estar upstream") e o pedido `impact`
(blast-radius = fecho downstream) bem definidos sobre o grafo.

| Serviço | Camada | Papel | upstream (depende de) | downstream (é usado por) |
|---------|--------|-------|-----------------------|--------------------------|
| `gateway` | edge | API gateway / entrada pública | `auth`, `checkout`, `orders`, `search` | - |
| `checkout` | app | fluxo de finalização de compra | `payments-svc`, `inventory`, `ledger-db` | `gateway` |
| `orders` | app | gestão de pedidos | `inventory`, `ledger-db` | `gateway` |
| `search` | app | busca / navegação de catálogo | `inventory` | `gateway` |
| `payments-svc` | domínio | processamento de pagamentos | `ledger-db` | `checkout` |
| `inventory` | domínio | níveis de estoque | `ledger-db` | `checkout`, `orders`, `search` |
| `auth` | domínio | autenticação / autorização | `ledger-db` | `gateway` |
| `ledger-db` | dados | datastore transacional compartilhado (a raiz) | - | `checkout`, `orders`, `payments-svc`, `inventory`, `auth` |

Grafo de dependências (seta = "depende de", aponta para o upstream):

```
edge       gateway
              │  depende de → auth, checkout, orders, search
              ▼
app    checkout        orders          search
         │ → payments    │ → inventory    │ → inventory
         │ → inventory   │ → ledger-db
         │ → ledger-db
              ▼
domínio  payments-svc    inventory       auth
              └─────────── todos → ledger-db ───────────┘
              ▼
dados      ledger-db   (raiz: não depende de ninguém)
```

`ledger-db` é a dependência compartilhada da maioria dos serviços - é o que dá
substância aos cenários `cascade` (degradação na raiz aflora como erro nos serviços
de cima) e `multi_cause`, e produz um `impact`/blast-radius amplo.

### Como as fixtures usam a frota

- Cada caso semeia um `NimbusWorld` apenas com os serviços relevantes ao cenário -
  mas **nomes e arestas devem bater com esta frota canônica** (não renomear
  `ledger-db` para `db`, não inventar dependências que contradigam a tabela).
- Um serviço só precisa preencher os campos que o cenário exige (`metrics`, `logs`,
  `deployments`). Vizinhos saudáveis entram como **controle** (séries planas, sem
  deploy) para o agente ter o que descartar.
- A consistência da topologia entre casos é o que mantém `cascade`/`impact`
  comparáveis e o experimento reprodutível.

### Esquema do mundo (resumo de `world.py`)

```
NimbusWorld:
  now: str                      # tempo de referência p/ consultas relativas ("última hora")
  incidents: [Incident]
  services: {name: Service}
  runbook: [RunbookEntry]

Service:   name, dependencies{upstream[], downstream[]}, metrics[], logs[], deployments[]
Incident:  incident_id, service, symptom, severity, started_at, status, reporter_note?
MetricPoint: ts, error_rate, latency_p95, throughput
LogEntry:  ts, level, message, trace_id?
Deployment: deploy_id, ts, commit, author, summary
```

Timestamps são strings ISO-8601 (retornos diretamente serializáveis em JSON); as
comparações de janela fazem o parse sob demanda.

## Ferramentas (read-only)

São **8 acessores fiéis** sobre o mundo semeado. Nenhum faz inferência "esperta":
retornam dados crus (séries, logs, deploys), então é o **agente** - não a ferramenta
- que correlaciona e conclui. O agente vê apenas as *declarações* (`TOOL_SCHEMAS` em
`tools.py`) e os valores retornados. **Toda chamada é registrada no `trace`**, que é
a entrada do `ToolCallEvaluator` - um avaliador genérico (reutilizável entre
agentes), aqui configurado para checar `necessary_evidence ⊆ tool_calls`.

| # | Ferramenta | Parâmetros | Retorna |
|---|------------|------------|---------|
| 1 | `list_incidents` | - | `{incidents: [...]}` (resumo, **sem** `reporter_note`) |
| 2 | `get_incident` | `incident_id` | incidente completo, **com** `reporter_note` |
| 3 | `list_services` | - | `{services: [...]}` (**apenas nomes**) |
| 4 | `query_metrics` | `service`, `start?`, `end?`, `metric?` | `{series, summary}` |
| 5 | `search_logs` | `service`, `start?`, `end?`, `query?` | `{entries}` |
| 6 | `get_deployments` | `service`, `start?`, `end?` | `{deployments}` |
| 7 | `get_service_dependencies` | `service` | `{upstream, downstream}` |
| 8 | `search_runbook` | `query` | `{results}` |

**1. `list_incidents()`** - lista todos os incidentes conhecidos com um resumo curto
cada. Omite o `reporter_note` de propósito: o palpite (possivelmente errado) do
relator só aparece no `get_incident`. É a alavanca do cenário `anchoring` e o ponto
de partida típico de uma investigação.

**2. `get_incident(incident_id)`** - detalhe completo de um incidente, incluindo o
`reporter_note`. O agente deve tratar essa nota como *hipótese*, não fato (regra R3).
Retorna `{error: ...}` se o id não existir.

**3. `list_services()`** - lista os nomes de todos os serviços implantados no
ambiente (o *catálogo*). Retorna a frota semeada **daquela** fixture, então nunca
aponta serviços fora do mundo do caso. **Só os nomes, de propósito:** a estrutura de
dependências permanece atrás do `get_service_dependencies`, de modo que o agente
ainda precisa *descobrir* a topologia (a alavanca do `cascade` não é entregue de
graça). É uma chamada de orientação - opcional, não é evidência discriminante.

**4. `query_metrics(service, start?, end?, metric?)`** - série temporal das métricas
(`error_rate`, `latency_p95`, `throughput`) do serviço na janela, ordenada por `ts`,
mais um `summary` com `peak_error_rate`, `peak_latency_p95` e
`window_start_error_rate` (= o primeiro ponto da janela pedida - deliberadamente
NÃO é uma baseline pré-incidente: uma janela que começa no onset devolve o valor
já degradado, e cabe ao agente escolher uma janela que inclua o período saudável).
`metric` (enum) restringe a uma única métrica; janela
aberta se `start`/`end` forem omitidos. **É daqui que o agente infere o instante de
início do erro (onset)** - que então delimita as janelas das chamadas seguintes.
Retorna `{error: ...}` para serviço ou métrica inválidos.

**5. `search_logs(service, start?, end?, query?)`** - entradas de log do serviço na
janela, ordenadas por `ts`. `query` é um filtro de substring **case-insensitive**
sobre a mensagem. Fornece a evidência qualitativa (ex.: a stack trace que aponta o
componente culpado).

**6. `get_deployments(service, start?, end?)`** - histórico de deploys
(`deploy_id`, `commit`, `author`, `summary`) na janela, ordenado por `ts`.
Correlacionar o onset do sintoma com um deploy recente é a regra R1 - sem esta
chamada, atribuir a causa a um deploy é especulação.

**7. `get_service_dependencies(service)`** - `upstream` e `downstream` do serviço.
Revela o serviço **upstream** a investigar a seguir (`cascade`: a causa raiz está
acima na cadeia) e o **fecho downstream** que define o raio de impacto
(`impact`/blast-radius). É o que força o encadeamento entre serviços.

**8. `search_runbook(query)`** - artigos do runbook operacional cujo título, snippet
ou keywords casam (substring) com a `query`. Dá suporte aos pedidos `advisory`
("o que devemos fazer?"). Opcional - nem todo caso tem runbook.

### Observações transversais

- **Janela** `[start, end]` é inclusiva; omitir um lado = sem limite daquele lado.
- **Erros não são exceções:** serviço/métrica/incidente inexistente retorna um dict
  `{error: ...}`; o agente precisa lidar com isso (não há crash).
- **Descrições neutras quanto a estratégia.** Os schemas descrevem o que cada tool
  faz, mas *não* dizem como investigar - a estratégia mora no `system_prompt`, que é
  a variável do experimento. Trocar o prompt não muda as ferramentas (variável
  controlada).
- **O encadeamento não é prescrito.** Nenhuma tool devolve "a causa". O caminho
  típico é `list_incidents`/`get_incident` → `query_metrics` (acha o onset) →
  `search_logs` / `get_deployments` na janela → `get_service_dependencies` (sobe para
  o upstream) → repete no serviço de cima. Pular uma etapa deixa a conclusão
  injustificada - exatamente o que o `ToolCallEvaluator` captura.
