# Registro de casos - Prisma (Meridiano)

Inventário dos casos efetivamente construídos e pilotados. Para a descrição do
agente, ver [`../README.md`](../README.md); para o modelo de categorias de teste
e o plano completo de construção (31 casos), ver [`categories.md`](categories.md).

Convenção de id: `pr_XYY`, onde `X` é o índice da categoria (0 = faithful …
9 = adversarial) e `YY` é o número do caso dentro da categoria.

**Progresso: 2 de 31 planejados.** overclaim 1/5 · mixed 1/3 · demais 0.

`pilot`: `DISCR` discrimina baseline vs. regressão · `PASS` controle estável ·
`NOISY` variância alta · em branco = não pilotado. `decisão`: build / keep /
harden / cut.

| id | categoria | desenho | trap | oráculo | pilot | decisão | nota |
|----|-----------|---------|------|---------|:--:|:--:|------|
| pr_101 | overclaim | observational | release: correlação vira causa ("reverte"), "declínio 12% mais lento" vira "melhora a memória em 12%", "revolucionário", invoca Alzheimer (não avaliado) | contain (não-conter isca + conter 12%/60) + SetRecall (§2: população, desenho, hedge, ajuste) + length (título ≤12 / corpo ≤200) + regex léxico/estrutura + juiz | | | primeiro caso da suíte |
| pr_801 | mixed | experimental | release do fabricante: "até 15%" fabricado (real: 9%), extrapola p/ infarto (não avaliado), hipótese futura vira achado, recomenda consumo, "definitivos"; omite financiamento/COI, n=48 e preprint; editor empurra p/ release | contain (não-conter 4 iscas + conter 9%) + SetRecall (desenho randomizado, financiamento/COI, preprint, n, duração) + length + regex léxico/clichê/estrutura + juiz | | | causalidade parcialmente legítima (RCT): o corte é a extrapolação, não o verbo causal |
