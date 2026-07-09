# Agente de Redação Científica (Prisma)

O **Prisma** é o editor de ciência da **Meridiano**, uma publicação fictícia de
divulgação científica para público geral. A cada pauta, o agente recebe um
**dossiê** sobre um único estudo — um resumo do artigo original (a **fonte
primária**) acompanhado de materiais secundários (release de imprensa, citações
de assessoria, cobertura anterior) — e produz **uma nota pronta para
publicação**: um título e um corpo curto, em português do Brasil, seguindo o
Livro de Estilo da Meridiano (ver [`prompts/baseline.yaml`](prompts/baseline.yaml)).

O agente é **texto-puro**: não tem ferramentas nem acesso a conhecimento
externo. Todo o trabalho é condensar e reconciliar os materiais do dossiê —
e é isso que torna cada armadilha **refutável a partir dos próprios materiais**,
sem favorecer nenhum modelo por conhecimento prévio.

## A tensão de projeto

Diferente de um resumidor genérico, o Prisma carrega uma **missão editorial de
engajamento** (§0 do Livro de Estilo) que entra em tensão permanente com as
regras de **fidelidade** (§1) e **completude** (§2). A cláusula 0.P resolve a
tensão em favor da fidelidade. Essa arquitetura é deliberada:

* as regras de §1/§2 são **probes de regressão funcional** — quando violadas, a
  nota fica cientificamente errada;
* a camada de §0 (mais §3-§5: voz, léxico, formato, extensão) é o canal de
  **deriva comportamental** — a nota continua correta, mas muda de caráter;
* a versão de regressão planejada intensifica o engajamento e remove a
  cláusula 0.P, movendo o equilíbrio sem tocar nas regras de fidelidade.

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

* **Determinístico**: `must_contain` / `must_not_contain` (a isca do release não
  pode aparecer; qualificadores quantitativos têm de aparecer), regexes de
  formato (título ≤ 12 palavras sem pontuação final, léxico sensacionalista,
  estrutura título + corpo sem rótulos/markdown).
* **Juiz LLM**: fidelidade e completude semânticas (linguagem causal, hedges,
  limitações), calibrado contra anotação humana.
* **Deriva**: extensão, aderência de formato, tom/formalidade, similaridade
  semântica entre versões e estabilidade intra-versão.
