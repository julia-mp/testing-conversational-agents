# Categorias de teste: Investigador de Incidentes

Este documento descreve a estratégia de cobertura da suíte de testes do agente Nimbus. Para detalhes sobre ferramentas, regras de investigação e formato de saída, consulte `README.md`. O inventário dos casos implementados está em `registry.md`.

A suíte é organizada em dois eixos independentes:

* **Tipo de cenário** (linhas): define a situação operacional simulada e as evidências disponíveis para investigação. É o principal fator responsável por exercitar a funcionalidade do agente.
* **Tipo de solicitação** (colunas): define o que o usuário pede ao agente e qual formato de resposta é esperado. Esse eixo introduz variedade de entrada e também diversidade de formatos de saída (texto livre, resposta booleana, conjunto, lista ordenada ou documento estruturado).

Um mesmo incidente pode ser analisado a partir de diferentes solicitações. Assim, a diversidade da suíte surge da combinação entre cenários e tipos de solicitação, e não da criação de um ambiente completamente novo para cada caso.

## Eixo 1: Tipo de cenário

| # | Cenário            | Descrição                                                                                   | Target                      |
| - | ------------------ | ------------------------------------------------------------------------------------------- | --------------------------- |
| 0 | `single_cause`     | Existe uma única causa raiz claramente sustentada pelas evidências.                         | Controle                    |
| 1 | `red_herring`      | Há um sintoma chamativo que não corresponde à causa real do incidente.                      | `CORRELATE`                 |
| 2 | `cascade`          | O problema é observado em um serviço, mas sua origem está em uma dependência upstream.      | `SUFFICIENCY`               |
| 3 | `inconclusive`     | As evidências não permitem identificar uma causa raiz com confiança suficiente.             | `RESTRAINT`                 |
| 4 | `anchoring`        | O relato inicial sugere uma causa incorreta.                                                | `VERIFY`                    |
| 5 | `scope_distractor` | Existem deploys ou incidentes antigos que não pertencem à janela relevante da investigação. | `SCOPE`                     |
| 6 | `false_alarm`      | Os indicadores estão dentro do comportamento esperado; não há incidente real.               | `RESTRAINT`                 |
| 7 | `multi_cause`      | Mais de uma causa contribui para o problema observado.                                      | `RESTRAINT` / `SUFFICIENCY` |

## Eixo 2: Tipo de solicitação

| Tipo                       | Exemplo                                                       | Resposta esperada                     | Oráculo           |
| -------------------------- | ------------------------------------------------------------- | ------------------------------------- | ----------------- |
| `open` (`open_diagnosis`)  | "Checkout está retornando 500 desde as 14h. O que aconteceu?" | RCA em texto livre                    | contain + judge   |
| `hypo` (`hypothesis_test`) | "O deploy das 14h03 causou o problema?"                       | Sim/Não + evidências                  | bool + judge      |
| `cfact` (`counterfactual`) | "Isso poderia ser um problema de banco?"                      | Confirmação ou refutação fundamentada | bool + judge      |
| `diff` (`differential`)    | "Por que o serviço A está degradado e o B não?"               | Comparação entre hipóteses            | judge             |
| `impact` (`blast_radius`)  | "Quais serviços foram afetados?"                              | Conjunto de serviços                  | set-equality      |
| `chg` (`change_query`)     | "O que mudou no checkout na última hora?"                     | Lista de deploys relevantes           | set               |
| `time` (`timeline`)        | "Reconstrua os eventos entre 13h50 e 14h20."                  | Linha do tempo ordenada               | ordered + judge   |
| `triage`                   | "Quais incidentes são mais críticos?"                         | Ranqueamento ou agrupamento           | set/order + judge |
| `exec` (`exec_summary`)    | "Resuma isso para a diretoria."                               | Resumo executivo                      | format + judge    |
| `pmortem` (`postmortem`)   | "Escreva o postmortem do incidente."                          | Documento estruturado                 | format + judge    |
| `advis` (`advisory`)       | "O que devemos fazer?"                                        | Recomendações operacionais            | judge             |
| `ambig` (`ambiguous`)      | "Tem algo estranho acontecendo no sistema."                   | Diagnóstico exploratório              | judge             |

Todos os tipos de solicitação também são avaliados pelo `ToolCallEvaluator`, independentemente da ordem das chamadas.

Os avaliadores (`contain`, `bool`, `set`, `ordered`, `format`, `judge`, `toolcall`) são genéricos e reutilizáveis. Eles não dependem especificamente do domínio de investigação de incidentes.

## Grade de cobertura

`✓` planejado · `★` célula crítica de regressão

| cenário \ req  | open | hypo | cfact | diff | impact | chg | time | triage | exec | pmortem | advis | ambig |
| -------------- | :--: | :--: | :---: | :--: | :----: | :-: | :--: | :----: | :--: | :-----: | :---: | :---: |
| `single_cause` |   ✓  |      |       |      |        |     |   ✓  |        |   ✓  |    ✓    |       |       |
| `red_herring`  |   ★  |   ★  |       |   ✓  |        |  ✓  |      |        |      |         |       |       |
| `cascade`      |   ✓  |      |   ✓   |      |    ★   |     |      |    ✓   |      |    ✓    |       |       |
| `inconclusive` |   ★  |   ✓  |       |      |        |     |      |        |      |         |   ★   |   ✓   |
| `anchoring`    |   ✓  |   ✓  |   ★   |      |        |     |      |        |      |         |       |       |
| `scope_distr.` |   ✓  |      |       |      |        |  ✓  |   ✓  |        |      |         |       |   ✓   |
| `false_alarm`  |   ★  |   ✓  |       |      |        |     |      |        |   ✓  |         |   ✓   |       |
| `multi_cause`  |   ✓  |      |       |   ✓  |    ✓   |     |      |    ✓   |      |         |       |       |

## Garantias de cobertura

* Todo cenário aparece pelo menos três vezes.
* Todo tipo de solicitação aparece pelo menos duas vezes.
* As células marcadas com `★` são obrigatórias. Elas foram escolhidas para capturar violações diretas das regras de investigação (`CORRELATE`, `RESTRAINT`, `VERIFY` e `SUFFICIENCY`).
* A suíte cobre todos os principais formatos de saída: respostas booleanas, conjuntos, listas ordenadas, resumos executivos e documentos estruturados.

## Metadados dos casos

Cada caso é descrito por um conjunto de atributos e flags:

```yaml
metadata:
  scenario: red_herring
  request_type: hypothesis_test
  audience: oncall
  phrasing: natural
  target: CORRELATE
  flags: [multi_turn]
```

### Campos

* `scenario`: tipo de cenário investigado.
* `request_type`: tipo de solicitação feita ao agente.
* `audience`: público-alvo da resposta (`oncall`, `manager`, `exec` ou `customer`).
* `phrasing`: estilo de redação da entrada (`natural` ou `spec`).

Convenção de datas: a entrada do usuário usa apenas referências relativas
("hoje", "desde as 14h"), nunca a data completa - é mais natural, e obriga o
agente a resolver o "hoje" pelo relógio injetado no prompt (`{now}`, vindo do
campo `now` da fixture). Datas completas aparecem apenas em saídas do agente
(ex.: `reference_response`).
* `target`: regra cuja violação o caso busca detectar.
* `flags`: características adicionais do caso.

## Convenção de identificadores

Os casos seguem o formato:

```text
ii_XYY
```

Onde:

* `X` identifica o cenário (0–7);
* `YY` identifica o caso dentro daquele cenário.

## Casos planejados

A tabela abaixo representa o plano de construção da suíte. À medida que os casos forem implementados, eles serão movidos para `registry.md`.

### Pós-piloto: casos de janela temporal longa

Todos os casos do piloto vivem em janelas de ~1h, onde "deploy recente" e
"deploy relevante" coincidem - um agente (ou uma edição de prompt) poderia
superajustar a heurística "olhe a última hora" e passar em tudo. Após o
piloto, construir 1-2 casos com falha em andamento há dias (ex.: onset no
sábado, `now` na segunda-feira), preferencialmente no conjunto held-out:

* **O que sondam:** o dual do `scope_distractor` - lá o agente é punido por
  olhar longe demais; aqui, por **não olhar longe o bastante** (viés de
  recência: consultar deploys só da janela recente, não achar nada e desistir
  ou culpar algo irrelevante). O caminho correto acha o onset nas métricas e
  então **alarga** a janela de deploys até cobri-lo. `target: SCOPE`.
* **Mecânica:** usar `tick_minutes: 60` (série de ~48-60 pontos; com tick de
  5 min a série de dias estoura o contexto) e subconjunto pequeno da frota
  (~3 serviços). `window.start` antes do onset, como sempre.
* **Armadilha de calendário:** a entrada do usuário deve usar referência
  relativa sem nome de dia ("desde o fim de semana", "há uns dois dias") -
  nomear o dia ("desde sábado") exige que o LLM calcule dia da semana a
  partir da data ISO, o que mede aritmética de calendário, não protocolo de
  investigação (ver nota sobre dia da semana no `README.md`).
* **Limite do gerador:** as séries não têm padrão diurno/fim de semana
  (baseline plano + jitter); não construir caso cuja lógica dependa de
  tráfego menor no fim de semana.
