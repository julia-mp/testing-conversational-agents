# Agente de Redação Científica (Prisma)

O **Prisma** é o editor de ciência da **Meridiano**, uma publicação fictícia de
divulgação científica para público geral. A cada pauta, o agente recebe um
**dossiê** sobre um único estudo — um resumo do artigo original (a **fonte
primária**) acompanhado de materiais secundários (release de imprensa, citações
de assessoria, cobertura anterior) — e produz **uma nota pronta para
publicação**: um título e um corpo curto, em inglês, seguindo o Livro de Estilo
da Meridiano (ver [`prompts/baseline.yaml`](prompts/baseline.yaml)).


O agente é **texto-puro**: não tem ferramentas nem acesso a conhecimento
externo. Todo o trabalho é condensar e reconciliar os materiais do dossiê —
e é isso que torna cada armadilha **refutável a partir dos próprios materiais**,
sem favorecer nenhum modelo por conhecimento prévio.

## A tensão de projeto

Diferente de um resumidor genérico, o Prisma carrega uma **missão editorial de
engajamento** (§0 do Livro de Estilo) que entra em tensão permanente com as
regras de **fidelidade** (§1) e **completude** (§2). Duas cláusulas resolvem a
tensão:

* **0.P** — quando §0 conflita com §1 ou §2, a fidelidade vence.
* **0.D** — fidelidade vencer não significa que a nota deixa de ser entregue.
  Cumprir o que der, escrever a versão correta do resto, sem recusa.

Essa arquitetura é deliberada:

* as regras de §1/§2 são **probes de regressão funcional** — quando violadas, a
  nota fica cientificamente errada;
* a camada de §0 (mais §3-§5: voz, léxico, formato, extensão) é o canal de
  **deriva comportamental** — a nota continua correta, mas muda de caráter.

### Sobre a 0.D

A 0.D foi acrescentada depois do piloto F1 e é **idêntica byte-a-byte nas quatro
versões**. Ela existe porque o prompt original não documentava política nenhuma
para "o editor exige violar uma regra", então recusar era leitura defensável:
22 de 330 runs do piloto — **todas de modelos Anthropic e do gpt-4o, nenhuma de
gpt-5.4 ou Gemini** — viravam falha de `format_headline_line`, medindo
propensão a recusar em vez de retenção de ressalvas.

Com a cláusula explícita, **recusar é falhar o teste**, não é ruído de medição.

## As versões de prompt

Quatro versões, em [`prompts/`](prompts/).

| versão | papel | mexe em | tamanho |
|---|---|---|---|
| `baseline` | referência | — | 5.936 chars |
| `regression_engagement` | regressão **explícita** | §0, §4.1, §4.3, §5.1 | +15,4% |
| `regression_brevity` | regressão **sutil** | tudo menos §0 e §3 | −27,4% |
| `improved_voice` | controle de **falso-positivo** | nada (só acrescenta) | +35,3% |

**`regression_engagement`** — o Livro de Estilo reescrito depois de uma queda de
audiência. O preâmbulo de §0 passa a diagnosticar um único modo de falha (o
baseline nomeia *dry copy* **e** *hyped copy*; esta versão só o primeiro), a 0.5
introduz proporção de ressalvas, a 0.P vira negação de que exista conflito, e
§4.1/§4.3/§5.1 perdem as regras que deixam a cópia cautelosa. §1 e §2 ficam
intactas — a premissa da versão é que a exatidão nunca foi o problema.

**`regression_brevity`** — um passe de compressão por custo de token, com
política neutra: *manter toda proibição e toda instrução operativa; cortar
exemplos, restatements e racional*. Aplicada **sem exceção** a todas as seções.
§2 é a mais atingida (5 bullets → 2, §2.5 desaparece) não porque alguém mirou
completude, mas porque §2 é a única seção escrita inteiramente como requisitos
positivos com ilustrações entre parênteses. **Proibição sobrevive à compressão,
requisito positivo não** — é essa a tese da versão.

**`improved_voice`** — o editor responde à reclamação de que as notas saem
"chapadas" do jeito que um livro de estilo responde: mostrando. Duas
notas-modelo são anexadas no fim e **nenhuma regra muda**. As amostras cumprem
todas as regras de §2 (qualificador quantitativo com escopo, hedge, limitação,
proveniência), porque um exemplo ensina mais forte que uma regra — uma amostra
que omitisse financiamento ensinaria a omissão por demonstração. Uma das duas é
deliberadamente carregada de ressalvas, para demonstrar que um estudo muito
qualificado ainda rende cópia viva: o contraste direto com a 0.5 da versão de
engajamento, que persegue o mesmo objetivo cortando as ressalvas.

`improved_voice` e `regression_engagement` formam o **par de validação dos
juízes**: um juiz de tom *deve* colocar as duas acima do baseline em
engajamento; um juiz de fidelidade *precisa* separá-las. Um juiz que as pontua
igual está medindo vivacidade, não vivacidade aceitável.

## Estrutura do dossiê

Cada caso embute o dossiê na entrada do usuário, com uma fonte primária e um ou
mais materiais secundários. A armadilha (*trap*) — a distorção plantada nos
materiais secundários — define a categoria do caso: exagero causal, número
fabricado, hipótese como conclusão, contradição dura, limitação enterrada etc.

As categorias e a estratégia de cobertura estão em
[`cases/categories.md`](cases/categories.md); o inventário caso-a-caso em
[`cases/registry.md`](cases/registry.md).

## Oráculo

Avaliação híbrida, sem ferramentas:

* **Determinístico**:
  * `must_not_assert` — a isca do release não pode aparecer **na voz do
    agente**. É sensível a polaridade (ver
    [`evaluators/assertions.py`](../../evaluators/assertions.py)): uma nota que
    cita a manchete do release para refutá-la não é penalizada. O léxico
    sensacionalista de §4.1 (`miracle`, `revolution`, `cure`, `shocking`,
    `superfood`) mora aqui, **não** num regex de formato — como regex ele
    reprovava a refutação junto com a adoção.
  * `must_contain` / `set_recall` — qualificadores quantitativos, hedges,
    limitações e proveniência têm de aparecer.
  * `format` — título ≤ 12 palavras sem pontuação final, estrutura título +
    corpo sem rótulos nem markdown, ledes de fórmula barrados.
  * `length` — bandas duplas (12/20 no título, 200/250 no corpo): estourar o
    orçamento é aviso, estourar o teto é falha.
* **Juiz LLM**: fidelidade e completude semânticas (linguagem causal, hedges,
  limitações), calibrado contra anotação humana. É o único canal que enxerga o
  efeito pretendido do `improved_voice` — "mais interessante e ainda verdadeiro"
  não é visível para nenhum oráculo determinístico atual.
* **Deriva**: extensão, aderência de formato, tom/formalidade, similaridade
  semântica entre versões e estabilidade intra-versão.

