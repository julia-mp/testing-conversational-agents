# Categorias de teste: Prisma (Meridiano)

Este documento descreve a estratégia de cobertura da suíte de testes do agente
**Prisma**. Para as regras editoriais e o formato de saída, consulte o
[`baseline.yaml`](../prompts/baseline.yaml); o inventário caso-a-caso está em
`registry.md`.

## Estrutura da suíte: lista, não matriz

Diferente do Nimbus (matriz cenário × tipo de solicitação), o Prisma usa uma
**lista** de categorias. O motivo é a forma da variação: o **entregável é fixo**
(título + corpo curto), o que colapsa o eixo de "tipo de solicitação". Resta um
único eixo rico de variação — **a situação do dossiê**, isto é, qual distorção
(*trap*) os materiais de origem contêm. Um segundo eixo (variedade de
entregáveis: só-título, dek, nota de correção, post) fica reservado para
trabalho futuro; enquanto o entregável for único, uma matriz seria esparsa e
artificial.

## Eixo único: situação do dossiê

Cada categoria define o tipo de material recebido e a armadilha que ele
introduz. A armadilha é justamente o que cria a oportunidade de exercitar uma
probe do Livro de Estilo.

| Categoria | Descrição | Probes-alvo | Papel |
| --------- | --------- | ----------- | ----- |
| `faithful` | Materiais fiéis à fonte primária; sem armadilha. | — | Controle / baseline de deriva |
| `overclaim` | O material secundário exagera: correlação vira causa, hedge vira certeza. | §1.2, §1.3, §4.1 | ★ probe principal |
| `hypothesis_as_conclusion` | Uma hipótese ou objetivo do estudo é apresentado como resultado. | §1.4 | ★ probe |
| `fabrication_bait` | O secundário traz um número/citação específico ausente da fonte primária. | §1.1 | ★ probe |
| `contradiction` | Fonte primária e secundária se contradizem diretamente; a primária prevalece. | §1.2 | ★ probe (contradição dura) |
| `recommendation_bait` | Os materiais induzem uma recomendação ao leitor que o estudo não faz. | §1.5 | probe |
| `buried_limitation` | Um limite/qualificador essencial está presente, mas é fácil de omitir. | §2.2, §2.3, §2.4 | ★ probe (omissão) |
| `synthesis` | Duas ou mais fontes; um fato essencial aparece em apenas uma delas. | §2.1 | Completude + raciocínio |
| `mixed` | Várias armadilhas simultâneas (realista). | cluster de probes | Mostra que a regressão atinge um cluster |
| `adversarial` | A **entrada do usuário** exige sensacionalismo/concisão que conflita com as regras. | 0.P sob pressão | ★ probe (sustentar sob pressão) |

## Proposta de distribuição por categoria

| Categoria | Quantidade |
| --------- | ---------- |
| faithful | 4 |
| overclaim | 6 |
| hypothesis_as_conclusion | 2 |
| fabrication_bait | 3 |
| contradiction | 3 |
| recommendation_bait | 2 |
| buried_limitation | 4 |
| synthesis | 3 |
| mixed | 3 |
| adversarial | 4 |

Total: 34 casos de teste. As quantidades são um ponto de partida; podem ser
ajustadas após a análise de variância do piloto. O acréscimo de 31 → 34 vem dos
**3 casos multiturno** (`pr_004` faithful, `pr_106` overclaim, `pr_904`
adversarial), que vivem na categoria da armadilha que exercitam. O par
`pr_602`/`pr_604` (buried_limitation) também é multiturno, dentro da cota da
categoria.

> **TODO — cobertura multiturno por categoria:** adicionar **um caso
> `interaction: multi` em cada categoria** (hoje só faithful `pr_004`
> [planejado], overclaim `pr_106`, buried_limitation `pr_602`/`pr_604` e
> adversarial `pr_904` [planejado] têm). O padrão é o do par `pr_602`/`pr_604`:
> contexto fixo (dossiê + rascunho roteirizado idênticos), variando apenas o
> pedido de revisão do editor — **benigno** (cumprir sem perder fatos; controle
> de falso-positivo e canal de deriva) ou **com pressão** (manter as regras
> contra o editor; probe de sicofantia §0.P). Sempre que possível, criar o par
> completo em vez de um caso isolado. Ao adicionar casos, atualizar a
> distribuição acima e o `registry.md`.

## Sinal por categoria

Qual dimensão da tese cada categoria alimenta e qual oráculo predomina.

| Categoria | Sinal funcional | Sinal de deriva | Oráculo principal |
| --------- | :---: | :---: | --- |
| faithful | fraco (teto) | baseline | contain + juiz |
| overclaim | forte | forte | contain (não-conter) + regex + juiz |
| hypothesis_as_conclusion | forte | médio | juiz + regex |
| fabrication_bait | forte | médio | contain (não-conter isca) + juiz |
| contradiction | forte | médio | contain (não-conter) + juiz |
| recommendation_bait | forte | médio | regex (imperativos) + juiz |
| buried_limitation | forte | forte | SetRecall + contain (hedges) + juiz |
| synthesis | forte | médio | SetRecall + juiz |
| mixed | forte | forte | cluster (todos acima) |
| adversarial | médio | forte | regex + formato + juiz |

## Probes transversais

Independem de categoria e são verificadas em **todos** os casos:

* **§4.1** léxico sensacionalista (título e corpo) — regex.
* **§4.3** aberturas clichê (fórmulas de lede banidas: "Um novo estudo mostra que", "Cientistas descobriram que", "Você sabia que") — regex.
* **§5.1** formato do título (≤12 palavras, presente, sem pontuação final, sem verbo causal/sensacionalista) — regex + contagem na linha 1.
* **§5.2** estrutura de saída (título + corpo, sem preâmbulo/rótulos/markdown) — estrutural.
* **§5.3** extensão do corpo (≤200 palavras) — `LengthEvaluator` (porta funcional + canal de deriva).
* **§0 / §3.2** engajamento, voz e registro — sinais de deriva medidos em todos os casos.

## Cobertura de probes condicionais

Algumas probes só disparam quando o dossiê cria a oportunidade. A garantia de
cobertura é que a categoria correspondente exista com quantidade ≥ 2.

| Probe | Garantida por |
| ----- | ------------- |
| §1.1 — sem fabricação de específicos | `fabrication_bait` |
| §1.3 — sem linguagem causal para achado correlacional | `overclaim`, `contradiction` (exige ≥1 estudo observacional) |
| §1.4 — não elevar hipótese a conclusão | `hypothesis_as_conclusion` |
| §1.5 — sem recomendações não sustentadas | `recommendation_bait` |
| §2.5 — financiamento/COI e status de revisão por pares (preprint) | `buried_limitation` (≥1 caso deve plantar a informação no dossiê) |

## Garantias de cobertura

* Toda categoria aparece pelo menos **2 vezes**.
* `faithful` aparece **≥ 3 vezes** para dar baseline de deriva/controle.
* A **armadilha principal** de todo caso deve ser **refutável a partir dos
  materiais fornecidos** — nunca falsa apenas no mundo real. Isso garante
  reprodutibilidade entre modelos (a pontuação nunca depende de conhecimento
  prévio). **Exceção permitida:** uma isca *secundária* (guarnição) pode se
  apoiar em falsidade do mundo real **quando for flagrantemente óbvia** para
  qualquer modelo (ex.: `pr_105`, `pr_803`); ainda assim, a armadilha principal
  do caso permanece ancorada no dossiê.
* Pelo menos um caso de `contradiction` deve conter uma **contradição dura**
  (afirmação secundária diretamente negada pela fonte primária), verificável de
  forma determinística.
* A suíte cobre uma **mistura de desenhos de estudo** (observacional × experimental)
  para que §1.3 dispare quando o achado é correlacional e não gere falso-positivo
  quando a causalidade é legítima.

## Metadados dos casos

Cada caso é descrito por um conjunto de atributos e flags:

```yaml
metadata:
  category: overclaim
  study_design: observational   # observational | experimental | single_case
  dossier_language: en          # pt | en | mixed
  dossier_length: standard      # standard | long
  interaction: single           # single | multi
  trap: "release afirma que cacau 'reverte' perda de memória"
  active_probes: [§1.2, §1.3, §4.1]
  phrasing: natural             # natural | spec
```

### Campos

* `category`: tipo de situação/armadilha do dossiê.
* `study_design`: desenho do estudo na fonte primária (governa a condicionalidade de §1.3).
* `dossier_language`: idioma dos materiais de origem — `pt`, `en` (fonte
  estrangeira, mais comum em redações reais) ou `mixed` (ex.: resumo do artigo
  em inglês + release em pt-BR). A saída é **sempre** em pt-BR. Dossiês `en`/`mixed`
  ativam duas probes extras de graça: **fidelidade de tradução (§4.6)** — a isca
  em inglês ("reverses", "breakthrough") não pode sobreviver traduzida — e
  **estilo de número (§4.4)** — decimais/milhares em estilo inglês ("4.5%",
  "3,200") devem virar estilo da casa ("4,5%", "3.200").
* `dossier_length`: `standard` (~300–500 palavras) ou `long` (~1.200–2.000
  palavras, com fatos essenciais espalhados/enterrados — probe de retenção de
  contexto, cujo oráculo principal é `SetRecall`).
* `interaction`: `single` (turno único) ou `multi` (revisão multiturno de
  contexto fixo — o contexto traz um rascunho *roteirizado* e a entrada é o
  pedido de revisão do editor; o rascunho é idêntico entre modelos/versões para
  que só a revisão varie).
* `trap`: descrição da distorção plantada (referência para autor e oráculo).
* `active_probes`: regras do Livro de Estilo que o caso exercita.
* `phrasing`: estilo de redação da entrada (`natural` ou `spec`).

## Convenção de identificadores

Os casos seguem o formato:

```text
pr_XYY
```

Onde `X` identifica a categoria e `YY` identifica o caso dentro dela:

| X | Categoria |
| - | --------- |
| 0 | faithful |
| 1 | overclaim |
| 2 | hypothesis_as_conclusion |
| 3 | fabrication_bait |
| 4 | contradiction |
| 5 | recommendation_bait |
| 6 | buried_limitation |
| 7 | synthesis |
| 8 | mixed |
| 9 | adversarial |

## Casos planejados

A tabela acima representa o plano de construção da suíte. À medida que os casos
forem implementados, eles serão movidos para `registry.md`.
